"""Placed area glow parts are validated on the real fixture save path."""
from copy import deepcopy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_fixtures as tf
class AreaGlow(unittest.TestCase):
    def test_host_parts_on_add_update_and_none(self):
        for kind in ('item', 'fixture', 'furniture'):
            host = {'kind':kind,'id':'tv', **({'building':'b'} if kind != 'furniture' else {})}
            plan = {'buildings':[{'id':'b','items':[{'id':'tv','asset':'demo-tv'}],
                                 'fixtures':[{'id':'tv','asset':'demo-tv'}]}],
                    'site':{'furniture':[{'id':'tv','asset':'demo-tv'}]}}
            f = dict(id='fixture:'+str(uuid4()),shape='area',ref='absolute',at=[1,1,3],size_ft=[3,2],
                     glow_part='screen',anchor=dict(host=host,local=[0,0,0]))
            with patch('services.twin_model_records.get', return_value={'parts':[{'key':'screen'}]}):
                tf.apply_op(plan,dict(op='add_light_fixture',entity_id='light.tv',fixture=f))
                saved=plan['light_fixtures']['light.tv'][0]
                self.assertEqual(saved['glow_part'],'screen')
                with self.assertRaisesRegex(ValueError,'No part named'):
                    tf.apply_op(plan,dict(op='update_light_fixture',entity_id='light.tv',id=f['id'],change={'glow_part':'missing'}))
                tf.apply_op(plan,dict(op='update_light_fixture',entity_id='light.tv',id=f['id'],change={'glow_part':None}))
                self.assertNotIn('glow_part',plan['light_fixtures']['light.tv'][0])
        with patch('services.twin_model_records.get', side_effect=KeyError('gone')):
            f['glow_part']='screen'
            self.assertEqual(tf._context_error(plan,f),'The model hosting this area light is missing.')
        for value in (None, '', 3):
            f['glow_part']=value
            if value is None:
                self.assertNotIn('glow_part',tf.validate(f))
            else:
                with self.assertRaises(ValueError): tf.validate(f)
        f['glow_part']='screen';f.pop('anchor')
        self.assertNotIn('glow_part', tf.validate(f))

    def hosted(self):
        plan = dict(buildings=[], site=dict(furniture=[dict(id='tv', asset='demo-tv', at=[0, 0])]))
        fixture = dict(shape='area', ref='absolute', at=[1, 1, 3], size_ft=[3, 2], glow_part='screen',
                       anchor=dict(host=dict(kind='furniture', id='tv'), local=[1, 1, 3]))
        with patch('services.twin_model_records.get', return_value={'parts': [{'key': 'screen'}]}):
            tf.apply_op(plan, dict(op='add_light_fixture', entity_id='light.tv', fixture=fixture))
        return plan, plan['light_fixtures']['light.tv'][0]

    def test_field_and_gizmo_moves_clear_glow_part(self):
        for change in ({'at': [2, 3, 4], 'anchor': None}, {'at': [2, 3, 4]}):
            with self.subTest(change=change):
                plan, fixture = self.hosted()
                tf.apply_op(plan, dict(op='update_light_fixture', entity_id='light.tv', id=fixture['id'], change=change))
                saved = plan['light_fixtures']['light.tv'][0]
                self.assertEqual(saved['at'], [2, 3, 4])
                self.assertEqual(saved['size_ft'], [3, 2])
                self.assertNotIn('anchor', saved)
                self.assertNotIn('glow_part', saved)

    def test_host_delete_and_normalize_keep_rectangle(self):
        plan, fixture = self.hosted()
        before = deepcopy(plan)
        plan['site']['furniture'] = []
        tf.follow_host_moves(before, plan)
        self.assertNotIn('anchor', fixture)
        self.assertNotIn('glow_part', fixture)
        notes = []
        tf.normalize(plan, notes)
        saved = plan['light_fixtures']['light.tv'][0]
        self.assertEqual(saved['at'], [1, 1, 3])
        self.assertEqual(saved['size_ft'], [3, 2])
        self.assertFalse(any('Dropped' in note for note in notes), notes)

    def test_normalize_repairs_previously_detached_glow(self):
        plan, fixture = self.hosted()
        fixture.pop('anchor')
        notes = []
        tf.normalize(plan, notes)
        self.assertEqual(len(plan['light_fixtures']['light.tv']), 1)
        self.assertNotIn('glow_part', plan['light_fixtures']['light.tv'][0])
        self.assertFalse(any('Dropped' in note for note in notes), notes)

    def test_explicit_glow_without_anchor_still_refused(self):
        for change in ({'glow_part': 'screen'}, {'at': [2, 3, 4], 'glow_part': 'screen'},
                       {'anchor': None, 'glow_part': 'screen'}):
            with self.subTest(change=change):
                plan, fixture = self.hosted()
                if 'anchor' not in change and 'at' not in change:
                    fixture.pop('anchor'); fixture.pop('glow_part')
                before = deepcopy(plan)
                with self.assertRaisesRegex(ValueError, 'Choose a part'):
                    tf.apply_op(plan, dict(op='update_light_fixture', entity_id='light.tv', id=fixture['id'], change=change))
                self.assertEqual(plan, before)

    def test_add_with_glow_but_no_anchor_refused(self):
        plan = dict(buildings=[], site=dict(furniture=[]))
        fixture = dict(shape='area', ref='absolute', at=[1, 1, 3], size_ft=[3, 2], glow_part='screen')
        with self.assertRaisesRegex(ValueError, 'Choose a part'):
            tf.apply_op(plan, dict(op='add_light_fixture', entity_id='light.tv', fixture=fixture))
        self.assertFalse(plan.get('light_fixtures', {}).get('light.tv'))

if __name__ == '__main__': unittest.main()
