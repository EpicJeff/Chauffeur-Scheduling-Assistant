"""Placed area glow parts are validated on the real fixture save path."""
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
        with self.assertRaises(ValueError): tf.validate(f)
if __name__ == '__main__': unittest.main()
