"""Run editing through model, local preview, history and Argyle entry points."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.pop('HA_BASE_URL',None)
os.environ['CHAUFFEUR_DATA_DIR']=tempfile.mkdtemp(prefix='chauffeur_runs_')
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from test_twin_runs_contract import building,record,joined_building
from services import twin_model, twin_model_ops as ops, twin_model_bridge as bridge, twin_runs as runs
from twin_live_node_rig import run as node


def house(): return twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[building()]))[0]
def command(action,**fields): return dict(op=action+'_run',building='demo',**fields)


class RunOps(unittest.TestCase):
    def test_end_pantry_and_hutch_round_trip(self):
        initial=house()
        op=command('add',wall='south',at=8,elements=[dict(type='pantry',width_in=9,faces='end'),
            dict(type='filler',width_in=3,variant='fluted'),dict(type='base',width_in=30,upper=dict(type='stacked',hutch=True))])
        model,_=ops.apply(initial,op)
        r=model['buildings'][0]['runs'][0]
        expected=copy.deepcopy(op['elements']);expected[1].pop('width_in')
        self.assertEqual(r['elements'],expected)
        round_trip=twin_model.normalize(bridge.assemble(bridge.flatten(model))[0])[0]
        self.assertEqual(round_trip['buildings'][0]['runs'][0]['elements'],r['elements'])
        self.assertEqual(node(r'''
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
const b=config.before.buildings[0];assert.equal(applyRunOperation(b,config.op),null);assert.deepEqual(b.runs,config.after.buildings[0].runs);
''',dict(before=bridge.flatten(initial),op=op,after=bridge.flatten(model))),0)

    def test_freestanding_tub_add_rotate_and_room_delete(self):
        cases=[]
        for position in (None,[4,7]):
            command_fields=dict(kind='bath_floor',room='left')
            if position is not None: command_fields['at']=position
            initial=house()
            for room in initial['buildings'][0]['rooms']: room['name']=room['id'].title()
            model,_=ops.apply(initial,command('add',**command_fields))
            cases.append(dict(plan=bridge.flatten(initial),op=command('add',**command_fields),expected=bridge.flatten(model)['buildings'][0]['runs']))
            r=model['buildings'][0]['runs'][0]
            self.assertEqual(r['elements'],[dict(type='freestanding_tub')])
            self.assertEqual(r['host'],dict(floor='left'))
            self.assertEqual(r['at'],position or [5,8])
            rotated,_=ops.apply(model,command('update',run=r['id'],rotation=397))
            self.assertEqual(rotated['buildings'][0]['runs'][0]['rotation'],37)
            cases.append(dict(plan=bridge.flatten(model),op=command('update',run=r['id'],rotation=397),expected=bridge.flatten(rotated)['buildings'][0]['runs']))
            deleted,_=ops.apply(rotated,dict(op='delete',building='demo',id='left'))
            self.assertFalse(deleted['buildings'][0]['runs'])
            cases.append(dict(plan=bridge.flatten(rotated),op=dict(op='delete',building='demo',id='left'),expected=[]))
        self.assertEqual(node(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){
 const result=applyLocal(c.plan,c.op);
 // Room topology deletion delegates to the server, exactly as for islands.
 if(c.op.op==='delete'){assert.equal(result,null);continue;}
 assert.ok(result,JSON.stringify(c.op));assert.deepEqual(result.plan.buildings[0].runs,c.expected);
}
''',dict(cases=cases)),0)

    def test_preset_refusal_names_both_supported_kinds(self):
        for kind in ('kitchen','island'):
            operation=command('add',kind=kind,wall='south',preset='single_vanity')
            with self.assertRaisesRegex(ValueError,r'^Choose built_in or bath for a preset\.$'):
                ops.apply(house(),operation)
        self.assertEqual(node(r'''
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
for(const kind of ['kitchen','island'])assert.equal(applyRunOperation(structuredClone(config.building),
 {op:'add_run',kind,wall:'south',preset:'single_vanity'}),'Choose built_in or bath for a preset.');
''',dict(building=bridge.flatten(house())['buildings'][0])),0)

    def test_bath_mirror_light_batches_are_atomic_and_wall_hosted(self):
        from services import twin_fixtures
        model,_=ops.apply(house(),command('add',kind='bath',wall='middle',side='left',at=8,preset='single_vanity'))
        # Generate precisely the operations the real card submits, including
        # UUIDs and anchors, then execute them through the canonical server.
        batches={}
        for style in ('sconces','bar','pendants'):
            from twin_editor_dom import PRELUDE, run_node
            import json
            code,output=run_node(PRELUDE+r'''
const {mirrorLightBatch}=await import(file('static/twin/editor/bath_lights.js'));
const b=input.plan.buildings[0];console.log('BATCH '+JSON.stringify(mirrorLightBatch(input.plan,b,b.runs[0],0,'add',{style:input.style,entity:'light.test_vanity'})));
''',dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(model),style=style))
            self.assertEqual(code,0,output)
            batch=json.loads(next(line[6:] for line in output.splitlines() if line.startswith('BATCH ')))
            batches[style]=batch
            before=copy.deepcopy(model)
            changed,_=ops.apply(model,batch)
            self.assertEqual(model,before,'one batch never mutates its input')
            lights=changed['buildings'][0]['runs'][0]['elements'][0]['upper']['lights']
            fixtures=changed['light_fixtures'][lights['entity']]
            self.assertEqual(len(fixtures),2 if style=='sconces' else 1)
            self.assertEqual(lights['ids'],[f['id'] for f in fixtures])
            for fixture in fixtures:
                twin_fixtures.validate(fixture)
                for anchor in fixture.get('anchors',[fixture.get('anchor')]):
                    self.assertEqual(anchor['host'],dict(kind='wall',id='middle',building='demo',frame='piece'))
            slid,_=ops.apply(changed,command('update',run='run:0',at=9))
            self.assertNotEqual(slid['light_fixtures'],changed['light_fixtures'],'run slides carry the owned model lamps')
            thickened=copy.deepcopy(changed)
            wall=next(w for w in thickened['buildings'][0]['walls'] if w['id']=='middle')
            wall['thickness']+=.25
            twin_fixtures.follow_host_moves(changed,thickened)
            for old,new in zip(fixtures,thickened['light_fixtures'][lights['entity']]):
                self.assertEqual(new.get('path',new.get('at')),old.get('path',old.get('at')))
                self.assertFalse(new.get('anchor') or any(new.get('anchors',[])),'wall thickness reshapes and detaches the rigid anchors')
            moved,_=ops.apply(changed,dict(op='move_wall',building='demo',wall='middle',by=1))
            a=moved['light_fixtures'][lights['entity']][0]
            b=fixtures[0]
            for point,old in zip(a.get('path',[a.get('at')]),b.get('path',[b.get('at')])):
                self.assertAlmostEqual(abs(point[0]-old[0]),1)
                self.assertAlmostEqual(point[1],old[1])
            deletion=dict(op='batch',ops=[*[dict(op='delete_light_fixture',entity_id=lights['entity'],id=fid) for fid in lights['ids']],command('delete',run='run:0')])
            deleted,_=ops.apply(changed,deletion)
            self.assertFalse(deleted['buildings'][0]['runs'])
            self.assertFalse(deleted['light_fixtures'].get(lights['entity']))
        broken=copy.deepcopy(batches['sconces'])
        broken['ops'][-1]['elements'][0]['upper']['lights']['entity']='switch.invalid'
        before=copy.deepcopy(model)
        with self.assertRaises(ops.Refused): ops.apply(model,broken)
        self.assertEqual(model,before,'a refused record rolls back the added fixtures too')

    def test_bath_presets_update_delete_mirrors(self):
        cases=[]
        with self.assertRaisesRegex(ValueError,'Choose single_vanity, double_vanity, vanity_tower, toilet, alcove_tub, walk_in_shower or tub_shower.'):
            ops.apply(house(),command('add',kind='bath',wall='south',preset='bad'))
        for preset in ['single_vanity','double_vanity','vanity_tower','toilet','alcove_tub','walk_in_shower','tub_shower']:
            model=house()
            for operation in [command('add',kind='bath',wall='south',at=8,preset=preset),
                    command('update',run='run:0',elements=[dict(type='vessel_vanity',variant='floating',upper=dict(type='medicine',mount='recessed'))]),
                    command('update',run='run:0',elements=[dict(type='tub',shower='head')]),
                    command('delete',run='run:0')]:
                before=bridge.flatten(model);model,_=ops.apply(model,operation)
                cases.append(dict(before=before,op=operation,after=bridge.flatten(model)))
        self.assertEqual(node(r'''
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
assert.equal(applyRunOperation(structuredClone(config.cases[0].before.buildings[0]),{op:'add_run',kind:'bath',wall:'south',preset:'bad'}),'Choose single_vanity, double_vanity, vanity_tower, toilet, alcove_tub, walk_in_shower or tub_shower.');
for(const c of config.cases){const b=structuredClone(c.before.buildings[0]);assert.equal(applyRunOperation(b,c.op),null);assert.deepEqual(b.runs,c.after.buildings[0].runs);}
''',dict(cases=cases)),0)

    def test_task32_table_operation_messages(self):
        model=house()
        for action,fields,expected in [
            ('add',dict(kind='island',form='table',room='left',at=[5,8]),'Added'),
            ('update',dict(run='run:0',height_in=30),'Changed'),
            ('delete',dict(run='run:0'),'Removed'),
        ]:
            model,words=ops.apply(model,command(action,**fields))
            self.assertTrue(words.startswith(f'{expected} the table.'),words)

    def test_task32_table_switch_uses_room_island_defaults(self):
        cases=[]
        for room in ('left','right'):
            model,_=ops.apply(house(),command('add',kind='island',form='table',room=room,at=[5,8]))
            before=bridge.flatten(model)
            operation=command('update',run='run:0',form='island',room=room)
            changed,words=ops.apply(model,operation)
            added,_=ops.apply(house(),command('add',kind='island',room=room,at=[5,8]))
            self.assertEqual(changed['buildings'][0]['runs'][0],added['buildings'][0]['runs'][0])
            self.assertIn('Changed the island.',words)
            cases.append(dict(before=before,op=operation,after=bridge.flatten(changed)))
        self.assertEqual(node(r'''
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const b=structuredClone(c.before.buildings[0]);assert.equal(applyRunOperation(b,c.op),null);assert.deepEqual(b.runs,c.after.buildings[0].runs);}
''',dict(cases=cases)),0)

    def test_task32_table_ops_and_form_switch(self):
        model=house();cases=[]
        for operation in [command('add',kind='island',form='table',room='left',at=[5,8]),
                          command('update',run='run:0',length_in=96,width_in=42,height_in=30,legs='inset'),
                          command('update',run='run:0',form='island',elements=[dict(type='base')]),
                          command('update',run='run:0',form='table',height_in=42)]:
            before=copy.deepcopy(model);model,_=ops.apply(model,operation)
            r=model['buildings'][0]['runs'][0]
            if r.get('form')=='table': self.assertNotIn('elements',r)
            else: self.assertNotIn('length_in',r)
            cases.append(dict(before=bridge.flatten(before),op=operation,after=bridge.flatten(model)))
        bad=[command('update',run='run:0',**{k:[]}) for k in ('elements','faces','seating','ends','back','uppers','appliances')]
        for operation in bad:
            snapshot=copy.deepcopy(model)
            with self.assertRaisesRegex(ValueError,r'A table has no cabinets\. Switch it to Island to add them\.'): ops.apply(model,operation)
            self.assertEqual(model,snapshot)
        self.assertEqual(node(r'''
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const b=structuredClone(c.before.buildings[0]);assert.equal(applyRunOperation(b,c.op),null);assert.deepEqual(b.runs,c.after.buildings[0].runs);}
for(const op of config.bad){const b=structuredClone(config.last.buildings[0]),snapshot=structuredClone(b);assert.equal(applyRunOperation(b,op),'A table has no cabinets. Switch it to Island to add them.');assert.deepEqual(b,snapshot);}
''',dict(cases=cases,bad=bad,last=bridge.flatten(model))),0)

    def test_task25_ops_round_trip(self):
        model,_=ops.apply(house(),command('add',wall='south',at=8,elements=[dict(type='base')]))
        cases=[]
        for e in [dict(type='rangetop',forward_in=2,model='range-top'),dict(type='filler',variant='fluted'),
                  dict(type='beverage_fridge',model='beverage'),dict(type='wine_column',variant='double',width_in=36,model='wine'),
                  dict(type='appliance_bay',model='bins'),dict(type='fridge',alcove=True),dict(type='sink',style='apron',forward_in=3)]:
            op=command('update',run='run:0',elements=[e],materials=dict(sink=dict(id='floor')))
            after,_=ops.apply(model,op)
            self.assertEqual(after['buildings'][0]['runs'][0]['elements'],[e])
            cases.append(dict(before=bridge.flatten(model),op=op,after=bridge.flatten(after)));model=after
        self.assertEqual(node(r'''
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const b=structuredClone(c.before.buildings[0]);assert.equal(applyRunOperation(b,c.op),null);assert.deepEqual(b.runs,c.after.buildings[0].runs);}
''',dict(cases=cases)),0)

    def test_fixture_fields_round_trip(self):
        model,_=ops.apply(house(),command('add',wall='south',at=8,elements=[dict(type='base')]))
        cases=[]
        for elements in [[dict(type='sink',style='apron',model='basin',faucet_model='tap',backsplash='full')],
                         [dict(type='sink',style='drop_in',faucet_model=None)],
                         [dict(type='cooktop',model='hob',upper=dict(type='microwave',height_in=18,model='micro'))],
                         [dict(type='range',upper=dict(type='chimney_hood',model='hood'))]]:
            op=command('update',run='run:0',elements=elements);after,_=ops.apply(model,op)
            self.assertEqual(after['buildings'][0]['runs'][0]['elements'],[{k:v for k,v in e.items() if v is not None} for e in elements])
            cases.append(dict(before=bridge.flatten(model),op=op,after=bridge.flatten(after)));model=after
        self.assertEqual(node(r"""
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const b=structuredClone(c.before.buildings[0]);assert.equal(applyRunOperation(b,c.op),null);assert.deepEqual(b.runs,c.after.buildings[0].runs);}
""",dict(cases=cases)),0)

    def test_update_built_in_depths(self):
        model,_=ops.apply(house(),command('add',kind='built_in',wall='south',at=8,elements=[dict(type='cabinet')]))
        operation=command('update',run='run:0',elements=[dict(type='cabinet',depth_in=30,upper=dict(type='cabinet',depth_in=18))])
        after,_=ops.apply(model,operation)
        self.assertEqual(after['buildings'][0]['runs'][0]['elements'],operation['elements'])
        self.assertEqual(node(r"""
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
const b=config.before.buildings[0];assert.equal(applyRunOperation(b,config.op),null);assert.deepEqual(b.runs,config.after.buildings[0].runs);
""",dict(before=bridge.flatten(model),op=operation,after=bridge.flatten(after))),0)

    def test_kitchen_details_updates_are_atomic_and_mirrored(self):
        model,_=ops.apply(house(),command('add',wall='south',at=8,elements=[dict(type='base',width_in=36)]))
        cases=[]
        for upper in ['stacked','chimney_hood','hutch','niche','floating_shelf']:
            op=command('update',run='run:0',elements=[dict(type='range' if upper=='chimney_hood' else 'base',width_in=36,upper=dict(type=upper))])
            after,_=ops.apply(model,op)
            self.assertEqual(after['buildings'][0]['runs'][0]['elements'][0]['upper']['type'],'cabinet' if upper=='hutch' else upper)
            if upper=='hutch':self.assertTrue(after['buildings'][0]['runs'][0]['elements'][0]['upper']['hutch'])
            cases.append(dict(before=bridge.flatten(model),op=op,after=bridge.flatten(after)))
        op=command('update',run='run:0',backsplash='full')
        after,_=ops.apply(model,op);self.assertEqual(after['buildings'][0]['runs'][0]['backsplash'],'full')
        cases.append(dict(before=bridge.flatten(model),op=op,after=bridge.flatten(after)))
        for fields in [dict(backsplash='bad'),dict(elements=[dict(type='base',width_in=18,upper=dict(type='niche'))]),dict(elements=[dict(type='sink',upper=dict(type='hutch'))])]:
            before=copy.deepcopy(model)
            with self.assertRaises(ValueError):ops.apply(model,command('update',run='run:0',**fields))
            self.assertEqual(model,before)
        bad=[command('update',run='run:0',**fields) for fields in [dict(backsplash='bad'),dict(elements=[dict(type='base',width_in=18,upper=dict(type='niche'))]),dict(elements=[dict(type='sink',upper=dict(type='hutch'))])]]
        self.assertEqual(node(r"""
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const b=structuredClone(c.before.buildings[0]);assert.equal(applyRunOperation(b,c.op),null);assert.deepEqual(b.runs,c.after.buildings[0].runs);}
for(const op of config.bad){const b=structuredClone(config.before.buildings[0]),snapshot=structuredClone(b);assert.equal(typeof applyRunOperation(b,op),'string');assert.deepEqual(b,snapshot);}
""",dict(cases=cases,bad=bad,before=bridge.flatten(model))),0)

    def island_kitchen(self, at=(27, 14)):
        b = building()
        b['joints'] = [dict(id=f'j{i}', level='ground', at=p)
                       for i, p in enumerate([[0, 0], [36, 0], [36, 22], [0, 22]])]
        b['walls'] = b['walls'][:4]
        b['rooms'] = [dict(id='kitchen', level='ground', joints=['j0', 'j1', 'j2', 'j3'],
                           polygon=[[0, 0], [36, 0], [36, 22], [0, 22]])]
        model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[b]))[0]
        return ops.apply(model, command('add', kind='island', room='kitchen', at=list(at)))[0]

    def test_room_drawing_rehosts_island_without_moving_it(self):
        operations = [
            dict(op='split_room', room='kitchen', **{'from': [20, 0], 'to': [20, 22]}),
            dict(op='add_wall', level='ground', **{'from': [20, 0], 'to': [20, 22]}),
            dict(op='draw_room', level='ground', polygon=[[20, 0], [36, 0], [36, 22], [20, 22]]),
        ]
        for operation in operations:
            with self.subTest(op=operation['op']):
                before = self.island_kitchen()
                after, _ = ops.apply(before, dict(building='demo', **operation))
                b = after['buildings'][0]
                old_room = next(r for r in b['rooms'] if r['id'] == 'kitchen')
                self.assertEqual(max(p[0] for p in old_room['polygon']), 20)
                right_room = next(r for r in b['rooms'] if min(p[0] for p in r['polygon']) == 20)
                island = b['runs'][0]
                self.assertEqual(island['host'], dict(floor=right_room['id']))
                self.assertEqual(island, dict(before['buildings'][0]['runs'][0], host=dict(floor=right_room['id'])))
                self.assertFalse(any(issue['kind'] == 'room' for issue in runs.run_fit(bridge.flatten(after)['buildings'][0], island)))
                self.assertEqual(before['buildings'][0]['runs'][0]['host'], dict(floor='kitchen'))

    def test_room_split_keeps_island_on_surviving_host(self):
        before = self.island_kitchen()
        after, _ = ops.apply(before, dict(op='split_room', building='demo', room='kitchen',
                                         **{'from': [0, 11], 'to': [36, 11]}))
        self.assertEqual(after['buildings'][0]['runs'], before['buildings'][0]['runs'])
        self.assertFalse(any(issue['kind'] == 'room' for issue in runs.run_fit(bridge.flatten(after)['buildings'][0], after['buildings'][0]['runs'][0])))

    def test_deleting_split_wall_rehosts_island_to_merged_room(self):
        start = self.island_kitchen()
        split, _ = ops.apply(start, dict(op='split_room', building='demo', room='kitchen',
                                        **{'from': [20, 0], 'to': [20, 22]}))
        b = split['buildings'][0]
        self.assertNotEqual(b['runs'][0]['host'], dict(floor='kitchen'))
        separator = next(w for w in b['walls'] if w.get('kind') == 'separator')
        merged, _ = ops.apply(split, dict(op='delete', building='demo', id=separator['id']))
        island = merged['buildings'][0]['runs'][0]
        self.assertEqual(island['host'], dict(floor='kitchen'))
        self.assertNotIn('state', island)
        self.assertEqual(island['at'], [27, 14])
        self.assertFalse(any(issue['kind'] == 'room' for issue in runs.run_fit(bridge.flatten(merged)['buildings'][0], island)))

    def test_room_moves_keep_island_host(self):
        split, _ = ops.apply(self.island_kitchen(), dict(op='split_room', building='demo', room='kitchen',
                                                        **{'from': [20, 0], 'to': [20, 22]}))
        b = split['buildings'][0]
        separator = next(w for w in b['walls'] if w.get('kind') == 'separator')
        moved, _ = ops.apply(split, dict(op='move_wall', building='demo', wall=separator['id'], by=[10, 0]))
        # Matches the local move preview: the host stays and room fit shows it.
        self.assertEqual(moved['buildings'][0]['runs'][0]['host'], b['runs'][0]['host'])
        self.assertTrue(any(issue['kind'] == 'room' for issue in runs.run_fit(bridge.flatten(moved)['buildings'][0], moved['buildings'][0]['runs'][0])))
        # Deleting something that is not a wall or corner leaves that red island alone.
        other, _ = ops.apply(moved, command('add', kind='island', room='kitchen', at=[5, 5]))
        other_id = other['buildings'][0]['runs'][-1]['id']
        cleared, _ = ops.apply(other, dict(op='delete', building='demo', id=other_id))
        self.assertEqual(cleared['buildings'][0]['runs'][0]['host'], b['runs'][0]['host'])

    def test_room_drawing_keeps_island_outside_every_room(self):
        before = self.island_kitchen(at=(45, 14))
        after, _ = ops.apply(before, dict(op='add_wall', building='demo', level='ground',
                                         **{'from': [20, 0], 'to': [20, 22]}))
        self.assertEqual(after['buildings'][0]['runs'], before['buildings'][0]['runs'])
        self.assertTrue(any(issue['kind'] == 'room' for issue in runs.run_fit(bridge.flatten(after)['buildings'][0], after['buildings'][0]['runs'][0])))

    def test_update_island_room_by_id_name_and_ambiguous_name(self):
        model = house()
        model['buildings'][0]['rooms'][1]['name'] = 'Dining'
        model, _ = ops.apply(model, command('add', kind='island', room='left', at=[5, 8]))
        for ref in ('right', 'Dining'):
            for position in (None, [15, 8]):
                with self.subTest(room=ref, at=position):
                    operation = command('update', run='run:0', room=ref, **({} if position is None else dict(at=position)))
                    after, words = ops.apply(model, operation)
                    island = after['buildings'][0]['runs'][0]
                    self.assertEqual(island['host'], dict(floor='right'))
                    self.assertEqual(island['at'], [5, 8] if position is None else position)
                    issues = runs.run_fit(bridge.flatten(after)['buildings'][0], island)
                    self.assertEqual(any(issue['kind'] == 'room' for issue in issues), position is None)
                    if position is None:
                        self.assertIn('outside the room', words)
                    self.assertEqual(model['buildings'][0]['runs'][0]['host'], dict(floor='left'))
        model['buildings'][0]['rooms'][0]['name'] = 'Dining'
        saved = copy.deepcopy(model)
        with self.assertRaises(ops.Refused) as refused:
            ops.apply(model, command('update', run='run:0', room='Dining'))
        self.assertEqual(str(refused.exception), 'More than one room is named Dining; use its room id.')
        self.assertEqual(model, saved)

    def test_island_rehost_uses_old_level_and_first_live_room(self):
        from services import twin_model_hosts as hosts
        b = self.island_kitchen()['buildings'][0]
        before = hosts.snapshot(b)
        original = copy.deepcopy(b['rooms'][0])
        candidates = [dict(original, id='other-level', level='upstairs'),
                      dict(original, id='ghost', state='ghost'),
                      dict(original, id='proposal', state='proposal'),
                      dict(original, id='first-live'), dict(original, id='second-live')]
        # A containing current host wins even over an earlier matching room.
        b['rooms'] = candidates + [original]
        hosts.rehost_islands(b, before)
        self.assertEqual(b['runs'][0]['host'], dict(floor='kitchen'))
        # A missing, ghost or proposed host uses its pre-derive level.
        for state in (None, 'ghost', 'proposal'):
            with self.subTest(old_host_state=state):
                b['runs'][0]['host'] = dict(floor='kitchen')
                b['rooms'] = candidates + ([] if state is None else [dict(original, state=state)])
                hosts.rehost_islands(b, before)
                self.assertEqual(b['runs'][0]['host'], dict(floor='first-live'))
                self.assertEqual(b['runs'][0]['at'], [27, 14])
        # A host the snapshot never saw (it was a ghost) falls back to its own level.
        b['runs'][0]['host'] = dict(floor='kitchen')
        b['rooms'] = candidates + [dict(original, state='ghost')]
        hosts.rehost_islands(b, {'rooms': {}})
        self.assertEqual(b['runs'][0]['host'], dict(floor='first-live'))

    def test_room_drawing_keeps_invalid_island_editable(self):
        for patch in (dict(at=[27, 14, 0]), dict(host=dict(floor=[]))):
            with self.subTest(patch=patch):
                before = self.island_kitchen()
                before['buildings'][0]['runs'][0].update(patch)
                after, _ = ops.apply(before, dict(op='add_wall', building='demo', level='ground',
                                                 **{'from': [20, 0], 'to': [20, 22]}))
                island = after['buildings'][0]['runs'][0]
                self.assertEqual(island['state'], 'ghost')
                for field, value in patch.items():
                    self.assertEqual(island[field], value)

    def test_built_in_preset_update_delete_and_batch_parity(self):
        model=house();b=model['buildings'][0]
        b['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left'),at=5,width_ft=4)]
        cases=[]
        for operation in [command('add',kind='built_in',wall='south',preset='fireplace_alcoves'),
                          command('update',run='run:0',fill=False,top=dict(height_in=84),style=dict(face_frame=False)),
                          command('update',run='run:0',fill=True),command('delete',run='run:1')]:
            before=bridge.flatten(model);after,words=ops.apply(model,operation)
            self.assertEqual(bridge.flatten(model),before)
            self.assertTrue(all(r['kind']=='built_in' and r.get('state')!='ghost' for r in after['buildings'][0]['runs']))
            if operation['op']=='add_run':self.assertEqual([r['id'] for r in after['buildings'][0]['runs']],['run:0','run:1'])
            if operation['op']=='delete_run':self.assertEqual(words,'Removed the built-in.')
            cases.append(dict(plan=before,op=operation,expected=after['buildings'][0]['runs']))
            model=after
        # Null = omitted parity: preset=None, side=None, host=None, kind=None, and default fill at midpoint.
        for extra in [command('add',wall='south',side=None,preset='bookcase_wall',kind=None),
                      command('add',wall='south',host=None,side=None,preset='bookcase_wall'),
                      command('add',wall='south',preset=None),
                      command('add',wall='south',kind='built_in',fill=True,elements=[dict(type='bookcase')])]:
            base=house();base['buildings'][0]['fireplaces']=b['fireplaces']
            before=bridge.flatten(base);after,words=ops.apply(base,extra)
            if extra.get('preset')=='bookcase_wall' or extra.get('fill'):
                # default `at` is the midpoint of the widest free span
                self.assertEqual(after['buildings'][0]['runs'][0]['kind'],'built_in')
                spans=runs._free_spans(bridge.flatten(base)['buildings'][0],'south','left')
                widest=max(spans,key=lambda s:(s[1]-s[0],s[1]))
                self.assertAlmostEqual(after['buildings'][0]['runs'][0]['at'],(widest[0]+widest[1])/2)
            else:
                self.assertEqual(after['buildings'][0]['runs'][0]['kind'],'kitchen')
            cases.append(dict(plan=before,op=extra,expected=after['buildings'][0]['runs']))
        # Fill add_run with no free span defaults to midpoint of the face line in both mirrors.
        blocked=house();blocked['buildings'][0]['openings']=[dict(id='d',wall='south',kind='door',at=5,width=20,head=7,sill=0)]
        op_blocked=command('add',wall='south',kind='built_in',fill=True,elements=[dict(type='bookcase')])
        before_b=bridge.flatten(blocked);after_b,_=ops.apply(blocked,op_blocked)
        line_b=runs.wall_face_line(before_b['buildings'][0],dict(wall='south',side='left'))
        self.assertAlmostEqual(after_b['buildings'][0]['runs'][0]['at'],(line_b['start']+line_b['end'])/2)
        cases.append(dict(plan=before_b,op=op_blocked,expected=after_b['buildings'][0]['runs']))
        model=house();model['buildings'][0]['fireplaces']=b['fireplaces']
        operation=dict(op='batch',ops=[command('add',wall='south',kind='built_in',preset='fireplace_alcoves'),command('update',run='run:1',top=dict(height_in=84))])
        after,_=ops.apply(model,operation)
        cases.append(dict(plan=bridge.flatten(model),op=operation,expected=after['buildings'][0]['runs']))
        with self.assertRaises(ops.Refused):ops.apply(house(),command('add',wall='south',kind='built_in',preset='fireplace_alcoves'))
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),result=applyLocal(c.plan,c.op);assert.ok(result,JSON.stringify(c.op));assert.deepEqual(c.plan,saved);assert.deepEqual(result.plan.buildings[0].runs,c.expected);}
""",dict(cases=cases)),0)

    def test_built_in_preset_http_single_undo_and_argyle_fit(self):
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store,agent_tools_v2 as agent
        model=house();model['buildings'][0]['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left'),at=5,width_ft=4)]
        with MemoryHouse(model,persist=True):
            client=TestClient(main.app);before=copy.deepcopy(twin_store.current_model());prior=twin_store.current_id()
            operation=command('add',wall='south',kind='built_in',preset='fireplace_alcoves')
            response=client.post('/api/house/editor/op',headers=_people()['parent'],json={'op':operation})
            self.assertEqual(response.status_code,200,response.text)
            after=copy.deepcopy(twin_store.current_model());self.assertEqual(len(after['buildings'][0]['runs']),2)
            twin_store.revert(prior);self.assertEqual(twin_store.current_model(),before)
            twin_store.revert(response.json()['round']);self.assertEqual(twin_store.current_model(),after)
            # Both generated runs' fit messages must survive Argyle's response.
            result=agent.handle_house_design(dict(action='edit',edit=command('add',wall='south',kind='built_in',preset='fireplace_alcoves',top=dict(height_in=144))),{'id':'tester','role':'parent'})
            self.assertEqual(result['status'],'ok',result)
            self.assertGreaterEqual(sum('ceiling' in s for s in result['fit']),2)
        prompt=agent.HouseDesignTool.model_fields['edit'].description
        for name in runs.BUILT_IN_PRESETS:self.assertIn(name,prompt)
        self.assertIn('fill?,top?',prompt)
        self.assertNotIn('including kind=kitchen|built_in',prompt)
        self.assertIn('update_run(building,run,...same fields including host={wall,side}, at, fill and top)',prompt)
        # Argyle preset guard when current_model() is None.
        with patch('services.twin_store.current_model',return_value=None), patch('services.twin_edit.save',return_value=dict(model=house())):
            res=agent.handle_house_design(dict(action='edit',edit=command('add',wall='south',kind='built_in',preset='bookcase_wall')),{'id':'tester','role':'parent'})
        self.assertEqual(res['status'],'ok',res)

    def test_update_run_kind_change_refused_and_missing_message(self):
        kitchen,_=ops.apply(house(),command('add',wall='south',at=8,elements=[dict(type='base',width_in=24)]))
        built_in,_=ops.apply(house(),command('add',wall='south',kind='built_in',at=8,elements=[dict(type='cabinet',width_in=24)]))
        k_to_b="A kitchen can't become a built-in. Delete it and add a built-in instead."
        b_to_k="A built-in can't become a kitchen. Delete it and add a kitchen instead."
        with self.assertRaisesRegex(ops.Refused,k_to_b):
            ops.apply(kitchen,command('update',run='run:0',kind='built_in',elements=[dict(type='cabinet')]))
        with self.assertRaisesRegex(ops.Refused,b_to_k):
            ops.apply(built_in,command('update',run='run:0',kind='kitchen',elements=[dict(type='base')]))
        with self.assertRaisesRegex(ops.Refused,'That kitchen or built-in is missing.'):
            ops.apply(house(),command('update',run='run:99',at=4))
        # Passing the same kind is accepted both ways.
        k_same,_=ops.apply(kitchen,command('update',run='run:0',kind='kitchen',at=6))
        self.assertEqual(k_same['buildings'][0]['runs'][0]['at'],6)
        b_same,_=ops.apply(built_in,command('update',run='run:0',kind='built_in',top=dict(height_in=84)))
        self.assertEqual(b_same['buildings'][0]['runs'][0]['top'],dict(height_in=84))
        # Two windows on a face: window_seat with at near the second window centres under that window in both mirrors.
        two_win=house();two_win['buildings'][0]['openings']=[
            dict(id='win:0',wall='south',kind='window',at=3,width=2,sill=2,head=7),
            dict(id='win:1',wall='south',kind='window',at=8,width=2,sill=2,head=7),
        ]
        ws_op=command('add',wall='south',kind='built_in',preset='window_seat',at=7.5)
        ws_after,_=ops.apply(two_win,ws_op)
        self.assertAlmostEqual(ws_after['buildings'][0]['runs'][0]['at'],10.0)
        self.assertEqual(node(r"""
const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
const {applyLocal,LocalMissing}=await import(file('static/twin/editor/local_ops.js'));
const kb=structuredClone(config.kitchen.buildings[0]);
assert.equal(applyRunOperation(kb,{op:'update_run',building:'demo',run:'run:0',kind:'built_in',elements:[{type:'cabinet'}]}),config.k_to_b);
assert.equal(applyLocal(config.kitchen,{op:'update_run',building:'demo',run:'run:0',kind:'built_in',elements:[{type:'cabinet'}]}),null);
// Falsy stored kind ('') matches Python's `or 'kitchen'` default.
const kbEmpty=structuredClone(config.kitchen.buildings[0]);kbEmpty.runs[0].kind='';
assert.equal(applyRunOperation(kbEmpty,{op:'update_run',building:'demo',run:'run:0',kind:'kitchen',at:6}),null);
const kbEmpty2=structuredClone(config.kitchen.buildings[0]);kbEmpty2.runs[0].kind='';
assert.equal(applyRunOperation(kbEmpty2,{op:'update_run',building:'demo',run:'run:0',kind:'built_in',elements:[{type:'cabinet'}]}),config.k_to_b);
const bb=structuredClone(config.built_in.buildings[0]);
assert.equal(applyRunOperation(bb,{op:'update_run',building:'demo',run:'run:0',kind:'kitchen',elements:[{type:'base'}]}),config.b_to_k);
assert.equal(applyLocal(config.built_in,{op:'update_run',building:'demo',run:'run:0',kind:'kitchen',elements:[{type:'base'}]}),null);
assert.equal(applyRunOperation(structuredClone(config.empty.buildings[0]),{op:'update_run',building:'demo',run:'run:99',at:4}),'That kitchen or built-in is missing.');
assert.throws(()=>applyLocal(config.empty,{op:'update_run',building:'demo',run:'run:99',at:4}),err=>err instanceof LocalMissing&&err.message==='That kitchen or built-in is missing.');
const ks=applyLocal(config.kitchen,{op:'update_run',building:'demo',run:'run:0',kind:'kitchen',at:6});
assert.ok(ks);assert.equal(ks.plan.buildings[0].runs[0].at,6);
const bs=applyLocal(config.built_in,{op:'update_run',building:'demo',run:'run:0',kind:'built_in',top:{height_in:84}});
assert.ok(bs);assert.deepEqual(bs.plan.buildings[0].runs[0].top,{height_in:84});
const ws=applyLocal(config.two_win,config.ws_op);
assert.ok(ws);assert.equal(ws.plan.buildings[0].runs[0].at,10);
""",dict(kitchen=bridge.flatten(kitchen),built_in=bridge.flatten(built_in),empty=bridge.flatten(house()),two_win=bridge.flatten(two_win),ws_op=ws_op,k_to_b=k_to_b,b_to_k=b_to_k)),0)

    def test_joined_default_and_slide_server_client(self):
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[joined_building()]))[0]
        cases=[]
        for operation in [command('add',wall='south'),command('update',run='run:0',at=-1),
                          command('update',run='run:0',at=10)]:
            before=bridge.flatten(model);model,words=ops.apply(model,operation)
            r=model['buildings'][0]['runs'][0]
            self.assertNotEqual(r.get('state'),'ghost')
            if operation['op']=='add_run':
                self.assertEqual(r['at'],11.75)
                self.assertEqual([e['type'] for e in r['elements']],['sink','dishwasher','base'])
            else:self.assertEqual(r['at'],operation['at'])
            cases.append(dict(plan=before,op=operation,expected=r))
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r);assert.deepEqual(r.plan.buildings[0].runs[0],c.expected);}
""",dict(cases=cases)),0)

    def test_outside_anchor_split_merge_and_move_parity(self):
        def span(b, r):
            frame = runs.run_frame(b, r)
            direction = -1 if r['host']['side'] == 'left' else 1
            return [frame['face'], [v + direction * frame['width_ft'] * frame['along'][i]
                                    for i, v in enumerate(frame['face'])]]

        cases = []
        for reverse in (False, True):
            for at in (10, -1):
                b = joined_building()
                if reverse:
                    next(w for w in b['walls'] if w['id'] == 'south')['joints'].reverse()
                model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[b]))[0]
                model, _ = ops.apply(model, command('add', wall='south',
                    side='right' if reverse else 'left', at=at, elements=[dict(type='base', width_in=36)]))
                plan = bridge.flatten(model)
                original_span = span(plan['buildings'][0], plan['buildings'][0]['runs'][0])
                for operation in [dict(op='split_wall', building='demo', wall='south', at=3),
                                  dict(op='delete', building='demo', id='j1'),
                                  dict(op='move_wall', building='demo', wall='south', by=[0, 1])]:
                    with self.subTest(reverse=reverse, at=at, op=operation['op']):
                        source = copy.deepcopy(model)
                        if operation['op'] == 'delete':
                            # Merges require degree-two joints, without the far-side partitions.
                            source['buildings'][0]['walls'] = [w for w in source['buildings'][0]['walls']
                                                              if not w['id'].startswith('far')]
                        plan = bridge.flatten(source)
                        after, _ = ops.apply(source, operation)
                        flat = bridge.flatten(after)['buildings'][0]
                        r = flat['runs'][0]
                        expected_span = [[v + (1 if i == 1 and operation['op'] == 'move_wall' else 0)
                                          for i, v in enumerate(point)] for point in original_span]
                        actual_span = span(flat, r)
                        for actual, expected in zip(actual_span, expected_span):
                            for value, want in zip(actual, expected): self.assertAlmostEqual(value, want)
                        if operation['op'] == 'split_wall':
                            self.assertEqual(r['host']['wall'], 'south~2' if at > 6 else 'south')
                            self.assertAlmostEqual(r['at'], at - 3 if at > 6 else at)
                        cases.append(dict(plan=plan, op=operation, expected=r, span=actual_span))
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){
 const saved=structuredClone(c.plan),result=applyLocal(c.plan,c.op);
 assert.deepEqual(c.plan,saved);
 // Joint deletion/merge is deliberately server-only, with no local carry.
 if(c.op.op==='delete'){assert.equal(result,null);continue;}
 assert.ok(result,JSON.stringify(c.op));const b=result.plan.buildings[0],r=b.runs[0];
 assert.deepEqual(r,c.expected);
 const f=runFrame(b,r),direction=r.host.side==='left'?-1:1;
 const span=[f.face,f.face.map((v,i)=>v+direction*f.width_ft*f.along[i])];
 span.forEach((p,i)=>p.forEach((v,j)=>assert.ok(Math.abs(v-c.span[i][j])<1e-8)));
}
""", dict(cases=cases)), 0)

    def test_delete_room_removes_only_its_runs(self):
        model=house()
        for room in model['buildings'][0]['rooms']: room['name']=room['id'].title()
        for fields in [dict(id='run:0',wall='west',at=8),
                       dict(id='run:1',wall='middle',side='left',at=8),
                       dict(id='run:2',wall='middle',side='right',at=8),
                       dict(id='run:3',wall='east',at=8)]:
            model,_=ops.apply(model,command('add',**fields))
        before=copy.deepcopy(model)
        after,_=ops.apply(model,dict(op='delete',building='demo',id='left'))
        self.assertEqual(model,before)
        kept=after['buildings'][0]['runs']
        self.assertEqual([r['id'] for r in kept],['run:2','run:3'])
        self.assertTrue(all(r.get('state','settled')=='settled' for r in kept))
        flat=bridge.flatten(after)['buildings'][0]
        self.assertTrue(all(runs.run_frame(flat,r)['room']['id']=='right' for r in kept))

    def test_argyle_add_id_and_update_run_lookup(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import agent_tools_v2 as agent
        with MemoryHouse(house(),persist=True):
            for stray in [None,'run:99']:
                with self.subTest(stray=stray):
                    result=agent.handle_house_design(dict(action='edit',edit=command('add',id='run:5',run=stray,wall='east',at=1)),{'id':'tester','role':'parent'})
                    self.assertEqual(result['status'],'ok',result)
                    self.assertTrue(any('wall end' in s for s in result['fit']),result)
                    agent.handle_house_design(dict(action='edit',edit=command('delete',run='run:5')),{'id':'tester','role':'parent'})
            result=agent.handle_house_design(dict(action='edit',edit=command('add',wall='east',at=1)),{'id':'tester','role':'parent'})
            self.assertTrue(result['fit'],result)
            result=agent.handle_house_design(dict(action='edit',edit=command('update',run='run:0',id='run:99',at=2)),{'id':'tester','role':'parent'})
            self.assertEqual(result['status'],'ok',result)
            self.assertTrue(any('wall end' in s for s in result['fit']),result)

    def test_argyle_empty_run_fallback(self):
        from services import agent_tools_v2 as agent
        from test_twin_house_save_stable import MemoryHouse
        with MemoryHouse(house(),persist=True), patch('services.twin_edit.save',return_value=dict(model=house())):
            result=agent.handle_house_design(dict(action='edit',edit=command('add',wall='east')),{'id':'tester','role':'parent'})
        self.assertEqual(result['status'],'ok',result)
        self.assertEqual(result['fit'],[])

    def test_argyle_kitchen_prompt_contract(self):
        from services.agent_tools_v2 import HouseDesignTool
        prompt=HouseDesignTool.model_fields['edit'].description
        for words in ['oven_tower (oven_micro/double_oven)','fridge (bare/panel)',
                      'bottom_in 24-120','height_in 6-96','depth_in 6-36','upper.depth_in 6-24','base cabinet at least 36 in wide',
                      'counts have no hard cap','Room fireplaces have no hard count cap',
                      'stacked|chimney_hood|niche|floating_shelf', 'hutch=true', 'faces=front|end', 'fill the island end behind the front run', 'rear cabinets fit between the two end cabinets', 'space between the end cabinets (the full box length when neither end is storage)', 'backsplash=uppers|full', 'hood and floating shelves default to box']:
            with self.subTest(words=words): self.assertIn(words,prompt)

    def test_ops_local_and_bridge(self):
        model=house(); cases=[]
        for operation in [command('add',wall='south'),
                          command('update',run='run:0',at=2,style=dict(crown=True)),
                          command('update',run='run:0',host=dict(wall='middle',side='right'),at=8),
                          command('delete',run='run:0')]:
            before=copy.deepcopy(model); after,words=ops.apply(model,operation)
            self.assertEqual(model,before)
            if operation['op']=='add_run':
                r=after['buildings'][0]['runs'][0]
                self.assertEqual(r['at'],9.8)
                self.assertEqual([e['type'] for e in r['elements']],['sink','dishwasher','base'])
            if operation.get('at')==2:
                self.assertIn('past the wall end',words)
                self.assertNotEqual(after['buildings'][0]['runs'][0].get('state'),'ghost')
            if operation['op']=='delete_run':
                self.assertEqual(words,'Removed the kitchen run.')
            cases.append(dict(plan=bridge.flatten(model),op=operation,expected=after['buildings'][0]['runs']))
            rebuilt,_=bridge.assemble(bridge.flatten(after),previous=after)
            self.assertEqual(rebuilt['buildings'][0]['runs'],after['buildings'][0]['runs'])
            model=after
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),r=applyLocal(c.plan,c.op);assert.ok(r,JSON.stringify(c.op));assert.deepEqual(c.plan,saved);assert.deepEqual(r.plan.buildings[0].runs,c.expected);}
""",dict(cases=cases)),0)

    def test_normalize_and_refusals(self):
        model=house(); b=model['buildings'][0]
        b['runs']=[record('absent')]
        normalized,_=twin_model.normalize(model)
        r=normalized['buildings'][0]['runs'][0]
        self.assertEqual(r['state'],'ghost')
        r['host']['wall']='south'; r['at']=1
        normalized,_=twin_model.normalize(normalized)
        self.assertEqual(normalized['buildings'][0]['runs'][0]['state'],'settled')
        self.assertTrue(runs.run_fit(bridge.flatten(normalized)['buildings'][0],normalized['buildings'][0]['runs'][0]))
        for operation in [command('add',wall='bad'),command('update',run='missing',at=2),command('add',wall='south',elements=[])]:
            with self.assertRaises(ops.Refused): ops.apply(house(),operation)
        model['buildings'][0]['runs']=[dict(record(),id=f'run:{i}') for i in range(60)]
        after,_=ops.apply(model,command('add',wall='south',at=8))
        self.assertEqual(len(after['buildings'][0]['runs']),61)
        normalized,_=twin_model.normalize(after)
        self.assertEqual(len(normalized['buildings'][0]['runs']),61)
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const after=applyLocal(config.plan,config.op);assert.ok(after);assert.equal(after.plan.buildings[0].runs.length,61);
""",dict(plan=bridge.flatten(model),op=command('add',wall='south',at=8))),0)

    def test_batch_and_atomic_refusal(self):
        members=[command('add',wall='east'),command('update',run='run:0',at=1),
                 command('delete',run='run:0'),command('add',wall='east'),command('update',run='run:0',at=4)]
        result,_=ops.apply(house(),dict(op='batch',ops=members))
        self.assertEqual(result['buildings'][0]['runs'][0]['at'],4)
        before=house()
        with self.assertRaises(ops.Refused): ops.apply(before,dict(op='batch',ops=[members[0],command('update',run='run:0',elements=[])]))
        self.assertNotIn('runs',before['buildings'][0])
        self.assertTrue(ops.preserves_room_geometry(members[0]))
        self.assertEqual(ops.normalization_buildings(members[0],before),{'demo'})
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const after=applyLocal(config.plan,{op:'batch',ops:config.members});assert.ok(after);assert.deepEqual(after.plan.buildings[0].runs,config.expected);
const saved=structuredClone(config.plan);assert.equal(applyLocal(config.plan,{op:'batch',ops:[config.members[0],{op:'update_run',building:'demo',run:'run:0',elements:[]}]}),null);assert.deepEqual(config.plan,saved);
""",dict(plan=bridge.flatten(before),members=members,expected=result['buildings'][0]['runs'])),0)

    def test_reverse_merge_and_legacy_delete(self):
        from services import twin_edit
        b=building();b['joints'].append(dict(id='split',level='ground',at=[20,8]))
        wall=next(w for w in b['walls'] if w['id']=='east');wall['joints']=['j1','split']
        b['walls'].append(dict(wall,id='east~1',joints=['j2','split']))
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[b]))[0]
        model,_=ops.apply(model,command('add',wall='east~1',side='right',at=3,elements=[dict(type='base',width_in=24)]))
        old=runs.run_frame(bridge.flatten(model)['buildings'][0],model['buildings'][0]['runs'][0])
        merged,_=ops.apply(model,dict(op='delete',building='demo',id='split'))
        r=merged['buildings'][0]['runs'][0];self.assertEqual(r['host']['side'],'left')
        new=runs.run_frame(bridge.flatten(merged)['buildings'][0],r)
        self.assertEqual(new['face'],old['face']);self.assertEqual(new['room']['id'],old['room']['id'])
        deleted,_=twin_edit.apply_model(merged,dict(op='delete',building='demo',piece='run:0'))
        self.assertEqual(deleted['buildings'][0]['runs'],[])
        self.assertEqual(node(r"""
const {deleteOperation,findPiece}=await import(file('static/twin/editor/piece_operations.js'));
const {structurePatch}=await import(file('static/twin/structure_patch.js'));
const rec=findPiece(config.plan,'run:0','demo');assert.equal(rec.kind,'run');assert.ok(rec.room);
assert.deepEqual(deleteOperation(config.plan,{kind:'run',id:'run:0',building:'demo'}),{op:'delete_run',building:'demo',run:'run:0'});
const before=config.plan.buildings[0],after=structuredClone(before);after.runs=[];
assert.ok(structurePatch(before,after).owners.has('run:0'));
""",dict(plan=bridge.flatten(merged))),0)

    def test_split_merge_move_delete(self):
        b=building();b['walls']=b['walls'][:4];b['joints']=b['joints'][:4]
        b['rooms']=[dict(id='room',level='ground',joints=['j0','j1','j2','j3'])]
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[b]))[0]
        model,_=ops.apply(model,command('add',wall='south',at=12))
        operation=dict(op='split_wall',building='demo',wall='south',at=8)
        split,_=ops.apply(model,operation)
        r=split['buildings'][0]['runs'][0]
        self.assertTrue(r['host']['wall'].startswith('south~')); self.assertEqual(r['at'],4)
        j=next(j for j in split['buildings'][0]['joints'] if j['at']==[8,0])
        merged,_=ops.apply(split,dict(op='delete',building='demo',id=j['id']))
        self.assertEqual(merged['buildings'][0]['runs'][0]['at'],12)
        moved,_=ops.apply(merged,dict(op='move_wall',building='demo',wall='south',by=[0,-1]))
        self.assertEqual(moved['buildings'][0]['runs'][0]['at'],12)
        deleted,_=ops.apply(moved,dict(op='delete',building='demo',id='south'))
        self.assertEqual(deleted['buildings'][0]['runs'],[])
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const s=applyLocal(config.plan,config.op);assert.ok(s);const r=s.plan.buildings[0].runs[0];assert.ok(r.host.wall.startsWith('south~'));assert.equal(r.at,4);
// Wall deletion follows the existing server topology path; run deletes preview locally.
const d=applyLocal(config.plan,{op:'delete_run',building:'demo',run:'run:0'});assert.ok(d);assert.deepEqual(d.plan.buildings[0].runs,[]);
""",dict(plan=bridge.flatten(model),op=operation)),0)

    def test_island_add_rotate_room_delete_kind_refusal_and_extension(self):
        # Default elements on wide room (short side >= 10 ft) vs narrow room (< 10 ft).
        model = house()
        for room in model['buildings'][0]['rooms']:
            room['name'] = room['id'].title()
        cases = []
        # Wide room 'left' is 10x16 (short side = 10 >= 10) -> sink 36, dishwasher 24, base drawers 18; omitted at -> centroid [5, 8].
        op_wide = command('add', kind='island', host=dict(floor='left'))
        before = bridge.flatten(model); after, words = ops.apply(model, op_wide)
        r = after['buildings'][0]['runs'][0]
        self.assertEqual(r['kind'], 'island')
        self.assertEqual(r['host'], dict(floor='left'))
        self.assertEqual(r['at'], [5, 8])
        self.assertEqual([e['type'] for e in r['elements']], ['sink', 'dishwasher', 'base'])
        self.assertEqual(r['elements'][2].get('variant'), 'drawers')
        self.assertTrue(words.startswith('Added the island.'), words)
        cases.append(dict(plan=before, op=op_wide, expected=after['buildings'][0]['runs']))
        # Rotate update (90, then 360 drops rotation), faces + seating update.
        model = after
        for op_u in [command('update', run='run:0', rotation=90),
                     command('update', run='run:0', rotation=360, faces='both', seating=dict(side='none'), ends=dict(left='waterfall'))]:
            before = bridge.flatten(model); after, _ = ops.apply(model, op_u)
            cases.append(dict(plan=before, op=op_u, expected=after['buildings'][0]['runs']))
            model = after
        self.assertNotIn('rotation', model['buildings'][0]['runs'][0])
        self.assertEqual(model['buildings'][0]['runs'][0]['faces'], 'both')
        self.assertEqual(model['buildings'][0]['runs'][0]['ends'], dict(left='waterfall'))
        # Narrow room (< 10 ft short side) -> default base 36.
        narrow = house()
        narrow['buildings'][0]['joints'][4]['at'] = [8, 0]
        narrow['buildings'][0]['joints'][5]['at'] = [8, 16]
        narrow, _ = twin_model.normalize(narrow)
        op_narrow = command('add', kind='island', host=dict(floor='left'), at=[4, 8])
        before_n = bridge.flatten(narrow); after_n, _ = ops.apply(narrow, op_narrow)
        self.assertEqual(after_n['buildings'][0]['runs'][0]['elements'], [dict(type='base', width_in=36)])
        cases.append(dict(plan=before_n, op=op_narrow, expected=after_n['buildings'][0]['runs']))
        # Extension update on a kitchen run (add, resize, remove with None).
        km = house()
        for op_k in [command('add', wall='south', at=10, elements=[dict(type='base', width_in=36)]),
                     command('update', run='run:0', extension=dict(end='end', length_in=48)),
                     command('update', run='run:0', extension=dict(end='start', length_in=36)),
                     command('update', run='run:0', extension=None)]:
            before_k = bridge.flatten(km); after_k, _ = ops.apply(km, op_k)
            cases.append(dict(plan=before_k, op=op_k, expected=after_k['buildings'][0]['runs']))
            km = after_k
        self.assertNotIn('extension', km['buildings'][0]['runs'][0])
        # Fill-off update_run without explicit `at` anchors at obstacle end on both server and client.
        fm = house(); fm['buildings'][0]['fireplaces'] = [dict(id='fire:0', host=dict(wall='south', side='left'), at=5, width_ft=4)]
        fm, _ = ops.apply(fm, command('add', kind='built_in', wall='south', preset='fireplace_alcoves'))
        op_fo = command('update', run='run:1', fill=False)
        before_fo = bridge.flatten(fm); after_fo, _ = ops.apply(fm, op_fo)
        # run:1 is in span [7, 19.75] touching fireplace at lo=7; default cabinet is 2 ft -> at = 7 + 2 = 9.
        self.assertAlmostEqual(after_fo['buildings'][0]['runs'][1]['at'], 9)
        cases.append(dict(plan=before_fo, op=op_fo, expected=after_fo['buildings'][0]['runs']))
        # Kind change refused on an island (and into an island).
        i_to_k = "An island can't become a kitchen. Delete it and add a kitchen instead."
        i_to_b = "An island can't become a built-in. Delete it and add a built-in instead."
        k_to_i = "A kitchen can't become an island. Delete it and add an island instead."
        with self.assertRaisesRegex(ops.Refused, i_to_k):
            ops.apply(model, command('update', run='run:0', kind='kitchen', host=dict(wall='south', side='left'), at=5))
        with self.assertRaisesRegex(ops.Refused, i_to_b):
            ops.apply(model, command('update', run='run:0', kind='built_in', host=dict(wall='south', side='left'), at=5))
        with self.assertRaisesRegex(ops.Refused, k_to_i):
            ops.apply(km, command('update', run='run:0', kind='island', host=dict(floor='left'), at=[5, 8]))
        # Room delete removes its islands and keeps islands in other rooms; room move leaves island in place; wall split skips islands.
        # Room name match uses lower() in Python to match JS toLowerCase() (Nit 7: 'Straße' matches 'straße', not 'strasse').
        eszett = house(); eszett['buildings'][0]['rooms'][0]['name'] = 'Straße'
        op_es_ok = command('add', kind='island', room='straße', at=[5, 8])
        after_es, _ = ops.apply(eszett, op_es_ok)
        self.assertEqual(after_es['buildings'][0]['runs'][0]['host'], dict(floor='left'))
        cases.append(dict(plan=bridge.flatten(eszett), op=op_es_ok, expected=after_es['buildings'][0]['runs']))
        with self.assertRaisesRegex(ops.Refused, 'Put the island on a room floor.'):
            ops.apply(eszett, command('add', kind='island', room='strasse', at=[5, 8]))
        rm_model = house()
        for room in rm_model['buildings'][0]['rooms']:
            room['name'] = room['id'].title()
        rm_model, _ = ops.apply(rm_model, command('add', id='run:0', kind='island', host=dict(floor='left'), at=[5, 8]))
        rm_model, _ = ops.apply(rm_model, command('add', id='run:1', kind='island', host=dict(floor='right'), at=[15, 8]))
        # Wall split on south skips islands without throwing or mutating island at/host.
        split_op = dict(op='split_wall', building='demo', wall='south', at=5)
        split_before = bridge.flatten(rm_model)
        split_after, _ = ops.apply(rm_model, split_op)
        self.assertEqual(split_after['buildings'][0]['runs'], rm_model['buildings'][0]['runs'])
        cases.append(dict(plan=split_before, op=split_op, expected=split_after['buildings'][0]['runs']))
        # Delete room 'left' removes run:0, keeps run:1.
        del_after, _ = ops.apply(rm_model, dict(op='delete', building='demo', id='left'))
        self.assertEqual([r['id'] for r in del_after['buildings'][0]['runs']], ['run:1'])
        self.assertEqual(del_after['buildings'][0]['runs'][0].get('state', 'settled'), 'settled')
        # Client parity for every local case + kind refusal + room delete / normalize parity.
        self.assertEqual(node(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {applyRunOperation,normalizeRuns}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){
  const saved=structuredClone(c.plan),res=applyLocal(c.plan,c.op);
  assert.ok(res,JSON.stringify(c.op));
  assert.deepEqual(c.plan,saved);
  assert.deepEqual(res.plan.buildings[0].runs,c.expected,JSON.stringify(c.op));
}
assert.equal(applyRunOperation(structuredClone(config.isl_plan.buildings[0]),{op:'update_run',building:'demo',run:'run:0',kind:'kitchen',host:{wall:'south',side:'left'},at:5}),config.i_to_k);
assert.equal(applyRunOperation(structuredClone(config.isl_plan.buildings[0]),{op:'update_run',building:'demo',run:'run:0',kind:'built_in',host:{wall:'south',side:'left'},at:5}),config.i_to_b);
assert.equal(applyRunOperation(structuredClone(config.k_plan.buildings[0]),{op:'update_run',building:'demo',run:'run:0',kind:'island',host:{floor:'left'},at:[5,8]}),config.k_to_i);
assert.equal(applyLocal(config.isl_plan,{op:'update_run',building:'demo',run:'run:0',kind:'kitchen',host:{wall:'south',side:'left'},at:5}),null);
// Deleting room delegates topology to server (null); deleting island locally removes it; missing room ghosts on normalizeRuns.
assert.equal(applyLocal(config.rm_plan,{op:'delete',building:'demo',id:'left'}),null);
const d=applyLocal(config.rm_plan,{op:'delete_run',building:'demo',run:'run:0'});
assert.ok(d);assert.deepEqual(d.plan.buildings[0].runs.map(r=>r.id),['run:1']);
const ghosted=structuredClone(config.rm_plan.buildings[0]);
ghosted.rooms=ghosted.rooms.filter(r=>r.id!=='left');
normalizeRuns(ghosted);
assert.equal(ghosted.runs[0].state,'ghost');assert.equal(ghosted.runs[0].why,'Put the island on a room floor.');
assert.notEqual(ghosted.runs[1].state,'ghost');
""", dict(cases=cases, isl_plan=bridge.flatten(model), k_plan=bridge.flatten(km), rm_plan=bridge.flatten(rm_model),
          i_to_k=i_to_k, i_to_b=i_to_b, k_to_i=k_to_i)), 0)

    def test_argyle_island_and_extension(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import agent_tools_v2 as agent
        m = house()
        m['buildings'][0]['rooms'][0]['name'] = 'Kitchen'
        m['buildings'][0]['rooms'][1]['name'] = 'Dining'
        with MemoryHouse(m, persist=True):
            # Add island by room name, omitted at -> centroid [5, 8], rotation & ends accepted.
            res = agent.handle_house_design(dict(action='edit', edit=command('add', kind='island', room='Kitchen', rotation=90, ends=dict(left='waterfall'))), {'id': 'tester', 'role': 'parent'})
            self.assertEqual(res['status'], 'ok', res)
            isl = res['model']['buildings'][0]['runs'][0]
            self.assertEqual(isl['kind'], 'island')
            self.assertEqual(isl['host'], dict(floor='left'))
            self.assertEqual(isl['at'], [5, 8])
            self.assertEqual(isl['rotation'], 90)
            self.assertEqual(isl['ends'], dict(left='waterfall'))
            self.assertIsInstance(res['fit'], list)
            # Move island close to wall -> walkway fit message returned in tool result!
            res2 = agent.handle_house_design(dict(action='edit', edit=command('update', run='run:0', at=[5, 4], rotation=0)), {'id': 'tester', 'role': 'parent'})
            self.assertEqual(res2['status'], 'ok', res2)
            self.assertTrue(any('Walkway' in msg for msg in res2['fit']), res2['fit'])
            # Argyle forwards room rehosts, with or without a new plan position.
            for room_ref, extra, expected_at in [('Dining', dict(at=[15, 8]), [15, 8]),
                                                ('left', {}, [15, 8])]:
                rehosted = agent.handle_house_design(dict(action='edit', edit=command('update', run='run:0', room=room_ref, **extra)), {'id': 'tester', 'role': 'parent'})
                self.assertEqual(rehosted['status'], 'ok', rehosted)
                moved = rehosted['model']['buildings'][0]['runs'][0]
                self.assertEqual(moved['host'], dict(floor='right' if room_ref == 'Dining' else 'left'))
                self.assertEqual(moved['at'], expected_at)
                if not extra:
                    self.assertTrue(any('outside the room' in msg for msg in rehosted['fit']), rehosted['fit'])
            # Add kitchen run + extension update via Argyle.
            res3 = agent.handle_house_design(dict(action='edit', edit=command('add', wall='south', at=5, elements=[dict(type='base', width_in=36)])), {'id': 'tester', 'role': 'parent'})
            self.assertEqual(res3['status'], 'ok', res3)
            res4 = agent.handle_house_design(dict(action='edit', edit=command('update', run='run:1', extension=dict(end='end', length_in=48))), {'id': 'tester', 'role': 'parent'})
            self.assertEqual(res4['status'], 'ok', res4)
            self.assertTrue(any('Counter extension' in msg for msg in res4['fit']), res4['fit'])
        prompt = agent.HouseDesignTool.model_fields['edit'].description
        self.assertIn('kind=island', prompt)
        self.assertIn('extension=', prompt)

    def test_http_undo_and_argyle(self):
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store,agent_tools_v2 as agent
        with MemoryHouse(house(),persist=True):
            client=TestClient(main.app)
            for operation in [command('add',wall='east'),command('update',run='run:0',at=1),command('delete',run='run:0')]:
                before=copy.deepcopy(twin_store.current_model()); prior=twin_store.current_id()
                response=client.post('/api/house/editor/op',headers=_people()['parent'],json={'op':operation})
                self.assertEqual(response.status_code,200,response.text)
                after=copy.deepcopy(twin_store.current_model())
                twin_store.revert(prior);self.assertEqual(twin_store.current_model(),before)
                twin_store.revert(response.json()['round']);self.assertEqual(twin_store.current_model(),after)
            for operation in [command('add',wall='east',at=1),command('update',run='run:0',at=2),command('delete',run='run:0')]:
                result=agent.handle_house_design(dict(action='edit',edit=operation),{'id':'tester','role':'parent'})
                self.assertEqual(result['status'],'ok',result)
                if operation['op']!='delete_run': self.assertTrue(any('wall end' in s for s in result['fit']),result)


if __name__=='__main__': unittest.main()
