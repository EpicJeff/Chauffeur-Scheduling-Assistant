"""Pure adapter calls, with Mammotion's area hash / registry shape from upstream."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.mower_adapters import adapter_for

EID = 'lawn_mower.renamed'
REGISTRY = [dict(entity_id=EID, platform='mammotion', device_id='dev'),
            dict(entity_id='switch.custom_front', platform='mammotion', device_id='dev',
                 unique_id='serial_1234', translation_key='area', original_name='Area Front'),
            dict(entity_id='switch.custom_back', platform='mammotion', device_id='dev',
                 unique_id='serial_-987', translation_key='area_plain', name='Back'),
            dict(entity_id='switch.other', platform='mammotion', device_id='other', translation_key='area'),
            dict(entity_id='switch.rain', platform='mammotion', device_id='dev', translation_key='rain')]
STATES = [dict(entity_id='switch.custom_front', state='on', attributes={'hash': 1234, 'friendly_name': 'Front'}),
          dict(entity_id='switch.custom_back', state='off', attributes={'hash': -987, 'friendly_name': 'Back'})]
SERVICES = [dict(domain='mammotion', services={'start_mow': {'fields': {'areas': {}}}})]


class Adapters(unittest.TestCase):
    def test_active_areas(self):
        self.assertIsNone(adapter_for(EID, []).active_areas(EID, STATES, []))
        adapter = adapter_for(EID, REGISTRY)
        self.assertEqual(adapter.active_areas(EID, STATES, REGISTRY), ['switch.custom_front'])
        registry = [{k: v for k, v in r.items() if k != 'translation_key'} for r in REGISTRY]
        self.assertEqual(adapter.active_areas(EID, STATES, registry), ['switch.custom_front'])
        self.assertEqual(adapter.active_areas(EID, [], registry), [])

    def test_generic(self):
        adapter = adapter_for(EID, [])
        self.assertEqual(adapter.areas(EID, STATES, [], SERVICES), dict(supported=False, reason="This mower's integration can't start by area.", areas=[]))
        with self.assertRaises(ValueError):
            adapter.start(EID, ['x'], STATES, [], SERVICES)
        self.assertIsNone(adapter.shapes(EID, STATES, [], SERVICES))

    def test_mammotion(self):
        adapter = adapter_for(EID, REGISTRY)
        areas = adapter.areas(EID, STATES, REGISTRY, SERVICES)
        self.assertTrue(areas['supported'])
        self.assertEqual(areas['areas'], [dict(key='switch.custom_back', name='Back'), dict(key='switch.custom_front', name='Front')])
        self.assertEqual(adapter.start(EID, ['switch.custom_front'], STATES, REGISTRY, SERVICES),
                         [('mammotion', 'start_mow', dict(entity_id=EID, areas=['switch.custom_front']))])
        self.assertEqual(adapter.start(EID, ['switch.custom_front'], STATES, REGISTRY, []),
                         [('switch', 'turn_off', dict(entity_id='switch.custom_back')),
                          ('switch', 'turn_on', dict(entity_id='switch.custom_front')),
                          ('lawn_mower', 'start_mowing', dict(entity_id=EID))])
        for keys in [[], ['switch.other'], ['switch.rain'], ['unknown']]:
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                adapter.start(EID, keys, STATES, REGISTRY, SERVICES)
        self.assertIsNone(adapter.shapes(EID, STATES, REGISTRY, SERVICES))

    def test_hash_identification_without_translation_key_or_device_name(self):
        registry = [{k: v for k, v in row.items() if k != 'translation_key'} for row in REGISTRY]
        self.assertEqual(len(adapter_for(EID, registry).areas(EID, STATES, registry, [])['areas']), 2)
        self.assertFalse(adapter_for(EID, registry).areas(EID, [], registry, [])['supported'])


if __name__ == '__main__':
    unittest.main()
