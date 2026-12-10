"""Fixture model-host attachments persist, follow rigid edits and detach on deletion."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_fixtures as tf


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
        host['position']=host.pop('at');before=deepcopy(model);host['position'][0]+=3
        tf.follow_host_moves(before,model)
        self.assertAlmostEqual(model['light_fixtures']['light.demo'][0]['at'][0],18,places=6)
        opening=dict(id='opening',model='window',wall='wall',at=4,width=2,sill=1,head=5,level='L1')
        building['walls']=[dict(id='wall',from_=[0,0],to=[10,0],level='L1',joints=['a','b'])]
        building['walls'][0]['from']=building['walls'][0].pop('from_')
        building['joints']=[dict(id='a',at=[0,0]),dict(id='b',at=[10,0])];building['openings']=[opening]
        fixture=model['light_fixtures']['light.demo'][0]
        fixture.update(at=[15,20,6],anchor=dict(host=dict(kind='opening',id='opening',building='house'),local=[1,0,3]))
        before=deepcopy(model);opening['at']=6;tf.follow_host_moves(before,model)
        self.assertEqual(fixture['at'],[17,20,6]);self.assertEqual(fixture['anchor']['host']['kind'],'opening')


if __name__ == '__main__':
    unittest.main()
