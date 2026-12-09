"""Porch sides edits, refusal, persistence, undo and batch composition."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='porch_sides_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from test_twin_porch_stairs_ops import house, detail
from services import twin_model, twin_model_ops as ops, twin_porch_sides as sides


def command(**fields):
    return dict(op='update_porch_sides', building='pool-cottage', porch='patio', **fields)


class Sides(unittest.TestCase):
    def test_railing_defaults_non_rail_lowers_and_preserves_rail_lowers(self):
        for prior in ({'screened': True}, {'sides': {'type': 'screened', 'lower': 'knee_wall'}},
                      {'sides': {'type': 'screened', 'lower': 'screen'}},
                      {'sides': {'type': 'screened', 'lower': 'cable'}}):
            with self.subTest(prior=prior):
                model = house()
                detail(model).update(copy.deepcopy(prior))
                before = copy.deepcopy(model)
                updated, _ = ops.apply(model, command(type='railing'))
                expected = {'type': 'railing'}
                if prior.get('sides', {}).get('lower') == 'cable':
                    expected['lower'] = 'cable'
                self.assertEqual(detail(updated)['sides'], expected)
                self.assertNotIn('screened', detail(updated))
                self.assertEqual(model, before)
                with self.assertRaisesRegex(ops.Refused, 'Choose pickets, cable or panel for the railing.'):
                    ops.apply(model, command(type='railing', lower='knee_wall'))
                self.assertEqual(model, before)

    def test_skip_points_keep_first_per_edge(self):
        updated, _ = ops.apply(house(), command(type='screened', skip=[[8, 0], [8.5, 0], [16, 6], [999, 999]]))
        self.assertEqual(detail(updated)['sides']['skip'], [[8, 0], [16, 6]])

    def test_merge_defaults_legacy_and_lost_skips(self):
        model = house()
        detail(model)['screened'] = True
        before = copy.deepcopy(model)
        updated, words = ops.apply(model, command(rail_in=40, skip=[[8, 0], [999, 999]]))
        self.assertEqual(model, before)
        self.assertIn('sides', words)
        self.assertNotIn('screened', detail(updated))
        self.assertEqual(detail(updated)['sides'], dict(type='screened', lower='screen', rail_in=40, skip=[[8, 0]]))
        updated, _ = ops.apply(updated, command(lower='pickets', materials={'frame': {'id': 'wood_floor'}}))
        self.assertEqual(detail(updated)['sides']['rail_in'], 40)
        updated, _ = ops.apply(updated, command(type='open', rail_in=36, lower='pickets', skip=[], materials={}))
        self.assertNotIn('sides', detail(updated))
        self.assertNotIn('screened', detail(updated))

    def test_refusals_leave_input_unchanged(self):
        for fields, words in [(dict(type='mesh'), 'Open'), (dict(rail_in=23), '24'),
                              (dict(rail_in=43), '42'), (dict(type='railing', lower='knee_wall'), 'pickets'),
                              (dict(skip='bad'), 'points'), (dict(materials={'bad': None}), 'material'),
                              ({}, 'settings')]:
            with self.subTest(fields=fields):
                model = house(); before = copy.deepcopy(model)
                with self.assertRaisesRegex(ops.Refused, words):
                    ops.apply(model, command(**fields))
                self.assertEqual(model, before)
        for state in ('ghost', 'proposal'):
            for where in ('room', 'detail'):
                model = house()
                (model['buildings'][0]['rooms'][0] if where == 'room' else detail(model))['state'] = state
                for op in (command(type='screened'), dict(op='batch', ops=[command(type='screened'), command(rail_in=40)])):
                    with self.assertRaisesRegex(ops.Refused, 'settled porch'):
                        ops.apply(model, op)

    def test_normalize_canonicalizes_and_drops_invalid_records(self):
        for raw in (dict(type='screened', rail_in=36, lower='pickets', skip=[], materials={'frame': None}),
                    dict(type='open')):
            model = house(); detail(model)['sides'] = raw
            normalized, _ = twin_model.normalize(model)
            self.assertEqual(detail(normalized).get('sides'), {'type': 'screened'} if raw['type'] == 'screened' else None)
        for raw in (None, [], 'bad', dict(type='bad'), dict(type='railing', lower='knee_wall'),
                    dict(type='screened', rail_in=99), dict(type='screened', materials=[])):
            model = house(); detail(model)['sides'] = raw
            normalized, _ = twin_model.normalize(model)
            self.assertNotIn('sides', detail(normalized))

    def test_batch_and_agent(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import agent_tools_v2 as agent, twin_store
        updated, _ = ops.apply(house(), dict(op='batch', ops=[command(type='screened'), command(rail_in=40)]))
        self.assertEqual(detail(updated)['sides'], dict(type='screened', rail_in=40))
        for prior in ({}, {'screened': True}, {'sides': {'type': 'screened', 'lower': 'knee_wall'}}):
            model = house()
            detail(model).update(prior)
            with self.subTest(prior=prior), MemoryHouse(model, persist=True):
                result = agent.handle_house_design(dict(action='edit', edit=command(type='railing')), {'id': 'tester', 'role': 'parent'})
                self.assertEqual(result['status'], 'ok', result)
                self.assertEqual(detail(twin_store.current_model())['sides'], {'type': 'railing'})

    def test_room_only_roomless_and_atomic_batch_refusal(self):
        for roomless in (False, True):
            model = house()
            if roomless:
                model['buildings'][0]['rooms'] = []
            else:
                model['buildings'][0].pop('porches_detail')
            changed, _ = ops.apply(model, command(type='screened'))
            self.assertEqual(detail(changed)['sides'], {'type':'screened'})
        model = house(); before = copy.deepcopy(model)
        with self.assertRaisesRegex(ops.BatchRefused, 'Batch member 2.*24'):
            ops.apply(model, dict(op='batch', ops=[command(type='screened'), command(rail_in=1)]))
        self.assertEqual(model, before)

    def test_real_editor_request_and_undo(self):
        from fastapi.testclient import TestClient
        import main
        from test_twin_house_save_stable import MemoryHouse
        from test_twin_model_ops_more import _people
        from services import twin_store
        with MemoryHouse(house(), persist=True):
            client = TestClient(main.app)
            for op in (command(type='screened'), command(type='railing'),
                       dict(op='batch', ops=[command(type='screened'), command(rail_in=40)])):
                before = copy.deepcopy(twin_store.current_model())
                prior = twin_store.current_id(); count = len(twin_store.rounds())
                response = client.post('/api/house/editor/op', headers=_people()['parent'], json={'op': op})
                self.assertEqual(response.status_code, 200, response.text)
                after = copy.deepcopy(twin_store.current_model())
                self.assertEqual(len(twin_store.rounds()), count + 1)
                twin_store.revert(prior)
                self.assertEqual(twin_store.current_model(), before)
                twin_store.revert(response.json()['round'])
                self.assertEqual(twin_store.current_model(), after)


if __name__ == '__main__': unittest.main()
