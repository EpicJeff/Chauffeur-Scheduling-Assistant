"""Bed mix edits use the normal save, validation and undo paths."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_bed_ops_')
os.environ.pop('HA_BASE_URL', None)
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_store as store, twin_edit, twin_model_ops as ops, twin_plant_mixes as mixes


class BedOps(unittest.TestCase):
    def setUp(self):
        plan = json.loads((Path(__file__).parent / 'fixtures/twin_edit_house.plan.json').read_text(encoding='utf-8'))
        plan['site']['beds'] = [dict(id='bed-test', polygon=[[0, 0], [10, 0], [10, 10], [0, 10]])]
        store.push_round(plan, 'build')
        self.mix = mixes.create(dict(name='Invented border', rows=[dict(plant={'preset': 'Bush 1'})]), 'test')

    def test_shared_default_seeds_for_person_and_argyle(self):
        for actor in ('person', 'agent'):
            original = store.current_model()
            operation = dict(op='add_site_item', list='planting', asset='Bush 1', at=[12, 12])
            first, _ = ops.apply(original, operation, actor)
            second, _ = ops.apply(original, operation, actor)
            a, b = first['site']['planting'][-1], second['site']['planting'][-1]
            self.assertIn(a['seed'], (1000, 1001, 1002))
            self.assertEqual((a['id'], a['seed']), (b['id'], b['seed']))
            explicit, _ = ops.apply(original, dict(operation, seed=7), actor)
            self.assertEqual(explicit['site']['planting'][-1]['seed'], 7)

    def set_mix(self, **change):
        return dict(op='set_bed_plants', list='beds', id='bed-test', plants=dict(mix=self.mix['id'], seed=7, **change))

    def test_set_actor_preserve_clear_and_refusals(self):
        original = store.current_model()
        for actor in ('person', 'agent'):
            model, _ = ops.apply(original, self.set_mix(holes=[[1, 1, 1]]), actor)
            bed = model['site']['beds'][0]
            self.assertEqual(bed['plants']['seed'], 7)
            changed, _ = ops.apply(model, dict(op='set_bed_plants', list='beds', id='bed-test', plants={'seed': 9}), actor)
            self.assertEqual(changed['site']['beds'][0]['plants']['holes'], [[1, 1, 1]])
            cleared, _ = ops.apply(changed, dict(op='set_bed_plants', list='beds', id='bed-test', plants={'mix': None}), actor)
            self.assertNotIn('plants', cleared['site']['beds'][0])
            self.assertEqual(bool(bed.get('src', {}).get('person')), actor == 'person')
        mixes.update(self.mix['id'], {'archived': True}, 'test')
        ops.apply(original, self.set_mix())
        for change in ({'mix': 'mix-missing'}, {'seed': -1}, {'seed': True}, {'seed': 2**31}, {'seed': 1.5}, {'holes': [[1, 1, -1]]}):
            operation = self.set_mix(); operation['plants'].update(change)
            with self.assertRaises(ValueError): ops.apply(original, operation)
        operation = self.set_mix(); operation['list'] = 'hardscape'
        with self.assertRaises(ValueError): ops.apply(original, operation)
        self.assertEqual(original, store.current_model())

    def test_conversion_validation_atomicity_large_conversion_and_undo(self):
        twin_edit.save(dict(op='add_site_item', list='planting', asset='Bush 1', at=[12, 12], height=2, seed=1), 'test')
        original_id = store.current_id()
        twin_edit.save(self.set_mix(), 'test')
        mixed_id = store.current_id()
        before = deepcopy(store.current_model())
        entry = dict(asset='Bush 1', at=[3, 4], height=2, scale_axes=[1.2, 1, .8], rotation=24, seed=8)
        operation = dict(op='make_bed_plants_editable', list='beds', id='bed-test', entries=[entry])
        for actor in ('person', 'agent'):
            model, _ = ops.apply(before, operation, actor)
            self.assertNotIn('plants', model['site']['beds'][0])
            plant = model['site']['planting'][-1]
            for key in entry: self.assertEqual(plant[key], entry[key])
        for entries in ([dict(entry, at=[float('nan'), 1])], [dict(entry, asset='unknown')], [dict(entry, height=-2)], [entry, dict(entry, scale_axes=[-1, 1, 1])], None):
            with self.assertRaises(ValueError): ops.apply(before, dict(operation, entries=entries))
            self.assertEqual(before, store.current_model())
        existing = deepcopy(before['site']['planting'])
        available = 1001
        twin_edit.save(dict(operation, entries=[entry] * available), 'test')
        self.assertEqual(len(store.current_model()['site']['planting']), len(existing) + available)
        self.assertEqual(store.current_model()['site']['planting'][:len(existing)], existing)
        for plant in store.current_model()['site']['planting'][-available:]:
            for key in entry:
                self.assertEqual(plant[key], entry[key])
        store.revert(mixed_id)
        empty = deepcopy(before); empty['site']['beds'][0].pop('plants')
        with self.assertRaises(ValueError): ops.apply(empty, operation)
        twin_edit.save(operation, 'test')
        self.assertNotIn('plants', store.current()['site']['beds'][0])
        store.revert(mixed_id)
        self.assertEqual(store.current_model()['site'], before['site'])
        store.revert(original_id)
        self.assertNotIn('plants', store.current()['site']['beds'][0])

    def test_per_bed_fill_keeps_shared_mix_and_validates(self):
        original = store.current_model()
        model, _ = ops.apply(original, self.set_mix(fill=.35))
        self.assertEqual(model['site']['beds'][0]['plants']['fill'], .35)
        from services.twin_model_bridge import flatten
        from services.twin_plan import normalize
        self.assertEqual(normalize(flatten(model))[0]['site']['beds'][0]['plants']['fill'], .35)
        self.assertEqual(mixes.get(self.mix['id'])['fill'], self.mix['fill'])
        for value in (0, 1.1, True, float('nan')):
            with self.assertRaises(ValueError): ops.apply(original, self.set_mix(fill=value))

    def test_argyle_fill_reset_mix_change_normalize_and_undo(self):
        from services.agent_tools_v2 import handle_house_design
        from services.twin_plan import normalize
        from services.twin_model_bridge import flatten
        from services.twin_lighting_rev import lighting_fingerprint
        actor = {'id': 'parent-test', 'role': 'parent'}
        def run(plants):
            result = handle_house_design({'action': 'edit', 'edit': dict(op='set_bed_plants', list='beds', id='bed-test', plants=plants)}, actor=actor)
            self.assertEqual(result['status'], 'ok', result)
        twin_edit.save(self.set_mix(), 'test')
        before = store.current_id()
        fingerprint = lighting_fingerprint(store.current_model())
        run({'fill': .4})
        filled = store.current_id()
        self.assertEqual(store.current_model()['site']['beds'][0]['plants']['fill'], .4)
        self.assertNotEqual(lighting_fingerprint(store.current_model()), fingerprint)
        run({'fill': None})
        self.assertNotIn('fill', store.current_model()['site']['beds'][0]['plants'])
        store.revert(filled)
        other = mixes.create(dict(name='Other border', rows=[dict(plant={'preset': 'Bush 2'})]), 'test')
        run({'mix': other['id']})
        self.assertNotIn('fill', store.current_model()['site']['beds'][0]['plants'])
        raw = flatten(store.current_model()); raw['site']['beds'][0]['plants']['fill'] = None
        clean, notes = normalize(raw)
        self.assertNotIn('fill', clean['site']['beds'][0]['plants'])
        self.assertFalse(any('fill' in note for note in notes))
        store.revert(filled)
        self.assertEqual(store.current_model()['site']['beds'][0]['plants']['fill'], .4)
        store.revert(before)
        self.assertNotIn('fill', store.current_model()['site']['beds'][0]['plants'])

    def test_archived_species_conversion_only(self):
        from services import twin_plants
        species = twin_plants.create(dict(name='Invented shrub', base='Bush 1', kind='shrub', season='evergreen'), 'test')
        mixes.update(self.mix['id'], {'rows': [{'plant': {'species': species['id']}}]}, 'test')
        twin_edit.save(self.set_mix(), 'test')
        twin_plants.update(species['id'], {'archived': True}, 'test')
        entry = dict(asset=species['id'], at=[3, 4], height=2, seed=1)
        with self.assertRaises(ValueError):
            ops.apply(store.current_model(), dict(entry, op='add_site_item', list='planting'))
        twin_edit.save(dict(op='make_bed_plants_editable', list='beds', id='bed-test', entries=[entry]), 'test')
        self.assertEqual(store.current_model()['site']['planting'][-1]['species'], species['id'])

    def test_argyle_list_set_shuffle_and_conversion(self):
        from services.agent_tools_v2 import handle_house_design
        actor = {'id': 'parent-test', 'role': 'parent'}
        def run(edit):
            return handle_house_design({'action': 'edit', 'edit': edit}, actor=actor)
        listed = run({'op': 'list_plant_mixes'})
        self.assertEqual(listed['status'], 'ok')
        self.assertTrue(any(m['id'] == self.mix['id'] and m['rows'][0]['plant'] == {'preset': 'Bush 1'} for m in listed['mixes']))
        self.assertEqual(run(self.set_mix())['status'], 'ok')
        out = run(dict(op='shuffle_bed_plants', list='beds', id='bed-test'))
        self.assertEqual(out['status'], 'ok')
        seed = store.current()['site']['beds'][0]['plants']['seed']
        self.assertTrue(0 <= seed <= 2147483647 and seed != 7)
        before = store.current_id()
        out = run(dict(op='make_bed_plants_editable', list='beds', id='bed-test'))
        self.assertFalse(out['changed'])
        self.assertIn('Select the bed', out['summary'])
        self.assertEqual(store.current_id(), before)
        out = run(dict(op='make_bed_plants_editable', list='beds', id='bed-test', entries=None))
        self.assertFalse(out['changed'])
        self.assertIn('Select the bed', out['summary'])
        out = run(dict(op='make_bed_plants_editable', list='beds', id='bed-test', entries=[dict(asset='Bush 1', at=[3, 4], height=2, seed=1)]))
        self.assertEqual(out['status'], 'ok')
        self.assertNotIn('plants', store.current()['site']['beds'][0])


if __name__ == '__main__': unittest.main()
