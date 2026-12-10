"""Fixture model-host attachments persist, follow rigid edits and detach on deletion."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from twin_editor_dom import PRELUDE, run_node

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_fixtures as tf, twin_effect_fixtures as effects


class ModelFixtureHosts(unittest.TestCase):
    def make(self, site, shape):
        piece = dict(id='host', asset='chair', at=[4, 5, 3], elevation=3 if site else 0,
                     level='L1', rotation=0)
        model = dict(buildings=[], site=dict(lot=[[-100,-100],[100,-100],[100,100],[-100,100]], terraces=[]), light_fixtures={})
        if site:
            model['site']['furniture'] = [piece]
        else:
            model['buildings'] = [dict(id='house', position=[10,20], base=2, levels=[dict(id='L1',elevation=0,ceiling=9)], items=[piece])]
        host = dict(kind='furniture' if site else 'item', id='host')
        if not site:
            host['building'] = 'house'
        at = [5,5,6] if site else [15,25,8]
        anchor = dict(host=host, local=[1,0,3])
        value = dict(shape=shape, ref='absolute', at=at, anchor=anchor)
        if shape == 'line':
            value.pop('at');value.pop('anchor')
            value.update(path=[at,[at[0]+1,at[1],at[2]]], anchors=[anchor,dict(host=host,local=[2,0,3])])
        elif shape == 'spot':
            value['aim'] = [at[0]+10,at[1],at[2]]
        elif shape == 'area':
            value.update(size_ft=[2,1], facing=[1,0,0], rotation_deg=23)
        elif shape == 'model':
            value.update(model='lamp', mount_normal=[1,0,0])
        tf.apply_op(model, dict(op='add_light_fixture',entity_id='light.demo',fixture=value))
        return model, piece

    def test_fixture_follows_moved_model(self):
        for site in (False, True):
            for shape in ('point','spot','line','area','model'):
                with self.subTest(site=site,shape=shape):
                    model, host = self.make(site,shape)
                    before = deepcopy(model)
                    host['at'] = [8,9,3];host['rotation'] = 90
                    with patch('services.twin_model_records.get', return_value=None):
                        tf.follow_host_moves(before,model)
                    fixture = model['light_fixtures']['light.demo'][0]
                    expected = [8,10,6] if site else [18,30,8]
                    point = fixture['path'][0] if shape == 'line' else fixture['at']
                    for v,e in zip(point,expected): self.assertAlmostEqual(v,e,places=6)
                    if shape == 'spot':
                        self.assertAlmostEqual(fixture['aim'][0],point[0],places=6)
                        self.assertAlmostEqual(fixture['aim'][1],point[1]+10,places=6)
                    if shape in ('model','area'):
                        direction=fixture['mount_normal' if shape=='model' else 'facing']
                        for v,e in zip(direction,[0,1,0]): self.assertAlmostEqual(v,e,places=6)
                    tf.validate(fixture)

    def test_deleting_model_detaches_like_wall_endpoint(self):
        for site in (False,True):
            for shape in ('point','spot','line','area','model'):
                model,_ = self.make(site,shape);before=deepcopy(model)
                if site: model['site']['furniture']=[]
                else: model['buildings'][0]['items']=[]
                tf.follow_host_moves(before,model)
                f=model['light_fixtures']['light.demo'][0];prior=before['light_fixtures']['light.demo'][0]
                self.assertEqual(f.get('at',f.get('path')),prior.get('at',prior.get('path')))
                if shape=='line':self.assertEqual(f['anchors'],[None,None])
                else:self.assertNotIn('anchor',f)

    def test_invalid_model_host_refused(self):
        model,_=self.make(True,'point');f=model['light_fixtures']['light.demo'][0]
        for anchor in (dict(host=dict(kind='nope',id='host'),local=[0,0,0]),dict(host=dict(kind='furniture',id='host'),local=[0,0])):
            with self.assertRaises(ValueError):tf.validate({**f,'anchor':anchor})

    def test_model_turns_with_host_when_mount_normal_stays_up(self):
        model,host=self.make(True,'model')
        model['light_fixtures']['light.demo'][0]['mount_normal']=[0,0,1]
        before=deepcopy(model);host['rotation']=90
        with patch('services.twin_model_records.get', return_value=None):tf.follow_host_moves(before,model)
        self.assertAlmostEqual(model['light_fixtures']['light.demo'][0]['rotation_deg'],90,places=6)

    def test_opening_model_and_free_position_host_follow(self):
        model,host=self.make(False,'point');building=model['buildings'][0]
        model['light_fixtures']['light.demo'][0]['anchor']['host']['frame'] = 'piece'
        host['position']=host.pop('at');before=deepcopy(model);host['position'][0]+=3
        tf.follow_host_moves(before,model)
        self.assertAlmostEqual(model['light_fixtures']['light.demo'][0]['at'][0],18,places=6)
        opening=dict(id='opening',model='window',wall='wall',at=4,width=2,sill=1,head=5,level='L1')
        building['walls']=[dict(id='wall',from_=[0,0],to=[10,0],level='L1',joints=['a','b'])]
        building['walls'][0]['from']=building['walls'][0].pop('from_')
        building['joints']=[dict(id='a',at=[0,0]),dict(id='b',at=[10,0])];building['openings']=[opening]
        fixture=model['light_fixtures']['light.demo'][0]
        fixture.update(at=[15,20,6],anchor=dict(host=dict(kind='opening',id='opening',building='house',frame='piece'),local=[1,0,3]))
        before=deepcopy(model);opening['at']=6;tf.follow_host_moves(before,model)
        self.assertEqual(fixture['at'],[17,20,6]);self.assertEqual(fixture['anchor']['host']['kind'],'opening')

    def parity_plan(self):
        return dict(buildings=[dict(id='house', position=[20, 30], rotation=37, base=4,
            levels=[dict(id='L2', elevation=11, ceiling=9)],
            rooms=[dict(id='room', level='L2', floor_offset_ft=1.25,
                        polygon=[[0, 0], [12, 0], [12, 8], [0, 8]])],
            walls=[{'id': 'wall', 'level': 'L2', 'from': [0, 0], 'to': [12, 0]}],
            items=[dict(id='item', at=[4, 5], level='L2', rotation=29, pitch=13, roll=-17)],
            openings=[dict(id='height', wall='wall', at=4, width=2, sill=2, height=4, level='L2'),
                      dict(id='head', wall='wall', at=8, width=2, sill=2, head=6, level='L2'),
                      *[dict(id=f'gable-{ridge}-{end}', section=f'roof-{ridge}', gable=end,
                             width=2, sill=1, head=4, **({'y': 4} if ridge == 'x' else {'x': 6}))
                        for ridge in ('x', 'y') for end in ('front', 'rear')]],
            roof=dict(sections=[dict(id=f'roof-{ridge}', ridge=ridge, rect=[0,0,12,8], plate=20)
                                for ridge in ('x', 'y')]))],
            site=dict(lot=[[-100,-100],[100,-100],[100,100],[-100,100]], terraces=[dict(
                id='pad', polygon=[[0,0],[10,0],[10,10],[0,10]], height=3, blend=6,
                edges=[{'edge':'sharp'}, {'edge':'slope'}, {'edge':'slope'}, {'edge':'slope'}])],
                furniture=[dict(id='chair', at=[5,5], elevation=.5, rotation=-31, pitch=9, roll=15)]),
            light_fixtures={})

    def js_anchors(self, plan, cases):
        code, output = run_node(PRELUDE + r"""
const {pointAnchor}=await import(file('static/twin/editor/point_snap.js'));
console.log(JSON.stringify(input.cases.map(c=>pointAnchor(input.plan,c.host,c.point,{preserveFrame:!!c.legacy}))));
""", {'root': Path(__file__).resolve().parents[1].as_posix(), 'plan': plan, 'cases': cases})
        self.assertEqual(code, 0, output)
        return json.loads(output.strip().splitlines()[-1])

    def test_js_python_frames_agree_for_models_and_openings(self):
        plan = self.parity_plan()
        for at in ([5,5], [12,5], [-2,5], [11,-1]):
            plan['site']['furniture'][0]['at'] = at
            cases = [dict(host=dict(kind=kind, id=hid, **({'building':'house'} if kind != 'furniture' else {})),
                          point=[27, 38, 21])
                     for kind, hid in [('item','item'), ('opening','height'), ('opening','head'), ('furniture','chair')]
                     + [('opening', f'gable-{ridge}-{end}') for ridge in ('x', 'y') for end in ('front', 'rear')]]
            for case, anchor in zip(cases, self.js_anchors(plan, cases)):
                with self.subTest(host=case['host'], at=at):
                    if case['host']['kind'] != 'furniture':
                        self.assertEqual(anchor['host'].get('frame'), 'piece')
                    actual = tf._anchor_transform(anchor['local'], tf._anchor_frame(plan, anchor['host'])[1])
                    self.assertLess(math.dist(actual, case['point']), 1e-6)

    def test_piece_gable_line_endpoint_follows_building_move_and_rotation(self):
        for ridge in ('x', 'y'):
            for end in ('front', 'rear'):
                with self.subTest(ridge=ridge, end=end):
                    plan = self.parity_plan()
                    point, free = [27,38,25], [28,39,26]
                    host = dict(kind='opening', id=f'gable-{ridge}-{end}', building='house')
                    anchor = self.js_anchors(plan, [dict(host=host, point=point)])[0]
                    self.assertEqual(anchor['host']['frame'], 'piece')
                    f = tf.validate(dict(id='fixture:00000000-0000-4000-8000-000000000001',
                        shape='line', ref='absolute', path=[point, free], anchors=[anchor, None]))
                    plan['light_fixtures'] = {'light.demo': [f]}
                    before = deepcopy(plan)
                    plan['buildings'][0].update(position=[40,50], rotation=103)
                    tf.follow_host_moves(before, plan)
                    yaw = math.radians(103-37)
                    dx, dy = point[0]-20, point[1]-30
                    expected = [40+dx*math.cos(yaw)-dy*math.sin(yaw),
                                50+dx*math.sin(yaw)+dy*math.cos(yaw), point[2]]
                    self.assertLess(math.dist(f['path'][0], expected), 1e-6)
                    self.assertEqual(f['path'][1], free)
                    self.assertEqual(f['anchors'], [anchor, None])

    def test_old_and_piece_line_anchors_follow_building_rigidly(self):
        for kind, hid in [('opening','height'), ('item','item')]:
            for legacy in (True, False):
                plan = self.parity_plan()
                host = dict(kind=kind, id=hid, building='house')
                points = [[27,38,21], [28,39,22]]
                cases = [dict(host=host, point=p, legacy=legacy) for p in points]
                anchors = self.js_anchors(plan, cases)
                if legacy:
                    # Historical frames from 6d3f43ad: opening = building only;
                    # free item's missing z = zero (then its authored rotation).
                    frames = [([20,30,4], [37,0,0])]
                    if kind == 'item':
                        frames.append(([4,5,0], [29,13,-17]))
                    for anchor, point in zip(anchors, points):
                        self.assertNotIn('frame', anchor['host'])
                        self.assertLess(math.dist(tf._anchor_transform(anchor['local'], frames), point), 1e-6)
                f = tf.validate(dict(id='fixture:00000000-0000-4000-8000-000000000001',
                    shape='line', ref='absolute', path=points, anchors=anchors))
                plan['light_fixtures'] = {'light.demo':[f]}
                before = deepcopy(plan)
                plan['buildings'][0].update(position=[40,50], rotation=103, base=7)
                tf.follow_host_moves(before, plan)
                for point, actual in zip(points, f['path']):
                    local = tf._anchor_transform(point, [([20,30,4],[37,0,0])], inverse=True)
                    expected = tf._anchor_transform(local, [([40,50,7],[103,0,0])])
                    self.assertLess(math.dist(actual, expected), 1e-6)
                self.assertEqual(f['anchors'], anchors)

    def test_frame_marker_validation_and_edits(self):
        plan = self.parity_plan()
        anchor = dict(host=dict(kind='item', id='item', building='house', frame='piece'), local=[0,0,1])
        tf.apply_op(plan, dict(op='add_light_fixture', entity_id='light.demo', fixture=dict(
            shape='point', ref='floor', building='house', level='L2', at=[25,35,3], anchor=anchor)))
        fixture = plan['light_fixtures']['light.demo'][0]
        tf.apply_op(plan, dict(op='update_light_fixture', entity_id='light.demo', id=fixture['id'], change=dict(offset_ft=.5)))
        self.assertEqual(plan['light_fixtures']['light.demo'][0]['anchor'], anchor)
        for bad in ('building', '', None, True, [], {}):
            with self.subTest(frame=bad), self.assertRaises(ValueError):
                tf.validate({**fixture, 'anchor': {**anchor, 'host': {**anchor['host'], 'frame':bad}}})

    def test_floor_reference_preserved_after_item_move(self):
        plan = self.parity_plan()
        point = [27,38,21]
        anchor = self.js_anchors(plan, [dict(host=dict(kind='item',id='item',building='house'), point=point)])[0]
        tf.apply_op(plan, dict(op='add_light_fixture', entity_id='light.demo', fixture=dict(shape='point',
            ref='floor', building='house', level='L2', at=[27,38,6], anchor=anchor)))
        before = deepcopy(plan)
        plan['buildings'][0]['items'][0]['at'][0] += 3
        tf.follow_host_moves(before, plan)
        f = plan['light_fixtures']['light.demo'][0]
        self.assertEqual((f['ref'],f['building'],f['level']), ('floor','house','L2'))
        a = math.radians(37)
        self.assertLess(math.dist(f['at'], [27+3*math.cos(a),38+3*math.sin(a),6]), 1e-6)

    def test_area_string_facing_remains_authored(self):
        for facing in ('down','up','out'):
            plan, host = self.make(True, 'area')
            f = plan['light_fixtures']['light.demo'][0]
            f['facing'] = facing
            before = deepcopy(plan)
            host['rotation'] = 90
            tf.follow_host_moves(before, plan)
            self.assertEqual(f['facing'], facing)
            expected = (23 + (-90 if facing == 'down' else 90)) % 360 if facing != 'out' else 23
            self.assertAlmostEqual(f['rotation_deg'], expected, places=6)

    def test_effect_point_anchor_follows_and_manual_move_detaches(self):
        plan = self.parity_plan()
        point = [27,38,21]
        anchor = self.js_anchors(plan, [dict(host=dict(kind='item',id='item',building='house'), point=point)])[0]
        effects.apply_op(plan, dict(op='add_effect_fixture', fixture=dict(type='fire', shape='point',
            ref='floor', building='house', level='L2', at=[27,38,6], anchor=anchor)))
        f = plan['effect_fixtures'][0]
        effects.apply_op(plan, dict(op='update_effect_fixture', id=f['id'], change=dict(strength=.5)))
        f = plan['effect_fixtures'][0]
        self.assertEqual(f['anchor'], anchor)
        before = deepcopy(plan)
        plan['buildings'][0]['items'][0]['at'][0] += 3
        tf.follow_host_moves(before, plan)
        a = math.radians(37)
        self.assertLess(math.dist(f['at'], [27+3*math.cos(a),38+3*math.sin(a),6]), 1e-6)
        self.assertEqual(effects.validate(f)['anchor'], anchor)
        effects.apply_op(plan, dict(op='update_effect_fixture', id=f['id'], change=dict(at=[28,38,6])))
        self.assertNotIn('anchor', plan['effect_fixtures'][0])


if __name__ == '__main__':
    unittest.main()
