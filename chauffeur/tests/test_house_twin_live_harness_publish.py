"""Offline regression checks for the live harness's published fixture rounds.

Run from chauffeur/: python tests/test_house_twin_live_harness_publish.py
No app server or browser is started; all store files live under TEMP.
"""
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_live_harness_publish_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parent))

import house_twin_live_harness as L  # noqa: E402
from services import twin_store  # noqa: E402


class HarnessPublishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        L.H.seed(L._names)
        L.SEED['model'] = copy.deepcopy(L.H.model())

    def setUp(self):
        L.reset()

    def edit_draft(self):
        def move(model):
            model['buildings'][0]['position'][0] += 1
            return model
        twin_store.update_model(move, 'edit', note='offline harness publish regression')

    def test_reset_publishes_the_linked_seed(self):
        self.edit_draft()
        self.assertNotEqual(twin_store.published_id(), twin_store.current_id())
        L.reset()
        self.assertEqual(twin_store.published_id(), twin_store.current_id())
        self.assertEqual(twin_store.published_model(), twin_store.current_model())
        building = L.H.building(twin_store.published_model(), L.POOL)
        kitchen = next(r for r in building['rooms'] if r['id'] == L.KITCHEN)
        self.assertEqual(kitchen['ha_area'], 'kitchen')
        self.assertTrue(any(a.get('device') == 'dev-k-ceiling' for a in building['anchors']))
        self.assertIsNone(twin_store.published_bake_key())

    def test_publish_draft_moves_published_to_the_edited_round(self):
        previous_id = twin_store.published_id()
        previous_model = twin_store.published_model()
        self.edit_draft()
        edited_id = twin_store.current_id()
        self.assertNotEqual(edited_id, previous_id)
        self.assertEqual(twin_store.published_id(), previous_id)
        self.assertEqual(twin_store.published_model(), previous_model)
        result = L.publish_draft()
        self.assertEqual(result, {'published': edited_id, 'key': None})
        self.assertEqual(twin_store.published_id(), edited_id)
        self.assertEqual(twin_store.published_model(), twin_store.current_model())
        self.assertEqual(twin_store.published_model()['buildings'][0]['position'][0],
                         previous_model['buildings'][0]['position'][0] + 1)


if __name__ == '__main__':
    unittest.main()
