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

    def test_make_single_plant_editable_undo_and_refusals(self):
        row_id = self.mix['rows'][0]['id']
        pin = dict(row=row_id, at=[6, 6], size=[2, 2, 2.5], rotation=45, seed=11, **{'from': [2, 2, 1.0]})
        twin_edit.save(self.set_mix(pins=[pin]), 'test')
        start_id = store.current_id()
        before = deepcopy(store.current_model())
        entry = dict(id='planting-single-1', asset='Bush 1', at=[3, 4], height=2, scale_axes=[1, 1, 1], rotation=15, seed=1000)
        # Generated plant -> adds planting + hole in one undo step
        twin_edit.save(dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry, hole=[3, 4, 1.2]), 'test')
        after_gen = store.current_model()
        self.assertEqual(after_gen['site']['planting'][-1]['id'], 'planting-single-1')
        self.assertEqual(after_gen['site']['beds'][0]['plants']['holes'], [[3, 4, 1.2]])
        self.assertEqual(len(after_gen['site']['beds'][0]['plants']['pins']), 1)
        # Single undo restores both bed and site.planting
        store.revert(start_id)
        self.assertEqual(store.current_model()['site'], before['site'])
        # Pinned plant with from -> adds planting, removes pin, and turns pin.from into a hole in one undo step
        entry2 = dict(entry, id='planting-single-2', at=[6, 6])
        twin_edit.save(dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry2, pin_index=0), 'test')
        after_pin = store.current_model()
        self.assertEqual(after_pin['site']['planting'][-1]['id'], 'planting-single-2')
        self.assertEqual(after_pin['site']['beds'][0]['plants']['pins'], [])
        self.assertEqual(after_pin['site']['beds'][0]['plants']['holes'], [[2, 2, 1.0]])
        store.revert(start_id)
        self.assertEqual(store.current_model()['site'], before['site'])
        # Refusals
        for bad in (
            dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry),
            dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry, hole=[3, 4, 1], pin_index=0),
            dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry, pin_index=5),
            dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry, hole=[3, 4, 0.01]),
            dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=dict(entry, asset='unknown'), hole=[3, 4, 1]),
        ):
            with self.assertRaises(ValueError):
                ops.apply(before, bad)
        empty = deepcopy(before); empty['site']['beds'][0].pop('plants')
        with self.assertRaises(ValueError):
            ops.apply(empty, dict(op='make_bed_plant_editable', list='beds', id='bed-test', entry=entry, hole=[3, 4, 1]))

    def test_restore_clears_holes_and_no_500_truncation(self):
        row_id = self.mix['rows'][0]['id']
        holes = [[1 + (i % 8), 1 + (i // 8) * 0.1, 0.5] for i in range(505)]
        pins = [dict(row=row_id, at=[2 + (i % 6), 2 + (i // 6) * 0.05], size=[1.5, 1.5, 2], rotation=float(i % 360), seed=i) for i in range(505)]
        twin_edit.save(self.set_mix(holes=holes, pins=pins), 'test')
        saved = store.current_model()['site']['beds'][0]['plants']
        self.assertEqual(len(saved['holes']), 505)
        self.assertEqual(len(saved['pins']), 505)
        from services.twin_plan import normalize
        from services.twin_model_bridge import flatten
        cleaned, notes = normalize(flatten(store.current_model()))
        self.assertEqual(len(cleaned['site']['beds'][0]['plants']['holes']), 505)
        self.assertEqual(len(cleaned['site']['beds'][0]['plants']['pins']), 505)
        self.assertFalse(any('500' in n for n in notes))
        before_restore = store.current_id()
        twin_edit.save(dict(op='set_bed_plants', list='beds', id='bed-test', plants={'holes': []}), 'test')
        self.assertEqual(store.current_model()['site']['beds'][0]['plants']['holes'], [])
        self.assertEqual(len(store.current_model()['site']['beds'][0]['plants']['pins']), 505)
        store.revert(before_restore)
        self.assertEqual(len(store.current_model()['site']['beds'][0]['plants']['holes']), 505)

    def test_move_site_item_rotate_and_reshape_carry_or_drop_holes_and_pins(self):
        row_id = self.mix['rows'][0]['id']
        holes = [[2, 2, 1.0], [8, 8, 1.0]]
        pins = [
            dict(row=row_id, at=[3, 3], size=[2, 2, 2], rotation=10, seed=1, **{'from': [7, 6, 1.25]}),
            dict(row=row_id, at=[9, 9], size=[2, 2, 2], rotation=20, seed=2, **{'from': [1, 1, 1.0]}),
        ]
        twin_edit.save(self.set_mix(holes=holes, pins=pins), 'test')
        # move_site_item with by carries holes, pins and pin.from rigidly
        moved, _ = ops.apply(store.current_model(), dict(op='move_site_item', list='beds', id='bed-test', by=[5, -3]))
        bed = moved['site']['beds'][0]
        self.assertEqual(bed['plants']['holes'], [[7, -1, 1.0], [13, 5, 1.0]])
        self.assertEqual([p['at'] for p in bed['plants']['pins']], [[8, 0], [14, 6]])
        self.assertEqual([p['from'] for p in bed['plants']['pins']], [[12, 3, 1.25], [6, -2, 1.0]])
        # update_site_shape rotation without polygon rotates holes, pins and pin.from + adjusts pin rotation
        rotated, _ = ops.apply(store.current_model(), dict(op='update_site_shape', list='beds', id='bed-test', rotation=90))
        rbed = rotated['site']['beds'][0]
        # Bed [0..10]x[0..10] centroid is (5,5); rotating (2,2) by +90 deg gives (8,2); (7,6) -> (4,7)
        self.assertAlmostEqual(rbed['plants']['holes'][0][0], 8.0, places=6)
        self.assertAlmostEqual(rbed['plants']['holes'][0][1], 2.0, places=6)
        self.assertAlmostEqual(rbed['plants']['pins'][0]['at'][0], 7.0, places=6)
        self.assertAlmostEqual(rbed['plants']['pins'][0]['at'][1], 3.0, places=6)
        self.assertAlmostEqual(rbed['plants']['pins'][0]['from'][0], 4.0, places=6)
        self.assertAlmostEqual(rbed['plants']['pins'][0]['from'][1], 7.0, places=6)
        self.assertAlmostEqual(rbed['plants']['pins'][0]['from'][2], 1.25, places=6)
        self.assertAlmostEqual(rbed['plants']['pins'][0]['rotation'], 100.0, places=6)
        # update_site_shape reshape shrinks bed to [0..5]x[0..5]: drops 1 hole + 1 pin (with its from); kept pin keeps its from
        expected_note = 'Dropped 2 removed or moved plants that were outside the new outline.'
        reshaped, words = ops.apply(store.current_model(), dict(
            op='update_site_shape', list='beds', id='bed-test', polygon=[[0, 0], [5, 0], [5, 5], [0, 5]]))
        sbed = reshaped['site']['beds'][0]
        self.assertEqual(sbed['plants']['holes'], [[2, 2, 1.0]])
        self.assertEqual([p['at'] for p in sbed['plants']['pins']], [[3, 3]])
        self.assertEqual(sbed['plants']['pins'][0]['from'], [7, 6, 1.25])
        self.assertIn(expected_note, words)
        saved = twin_edit.save(dict(
            op='update_site_shape', list='beds', id='bed-test', polygon=[[0, 0], [5, 0], [5, 5], [0, 5]]), 'test')
        self.assertEqual(saved.get('bed_note'), expected_note)
        # update_site_shape refuses mix, seed, fill changes or clearing plants (only holes/pins may differ)
        other_mix = mixes.create(dict(name='Other mix S4', rows=[dict(plant={'preset': 'Bush 2'})]), 'test')
        cur_model = store.current_model()
        cur_plants = cur_model['site']['beds'][0]['plants']
        for bad_plants in (
            {**cur_plants, 'mix': other_mix['id']},
            {**cur_plants, 'seed': cur_plants['seed'] + 1},
            {**cur_plants, 'fill': 0.5},
            None,
        ):
            with self.assertRaises(ValueError):
                ops.apply(cur_model, dict(op='update_site_shape', list='beds', id='bed-test', plants=bad_plants))
        ok_plants = {**cur_plants, 'holes': [[1, 1, 0.5]]}
        updated, _ = ops.apply(cur_model, dict(op='update_site_shape', list='beds', id='bed-test', plants=ok_plants))
        self.assertEqual(updated['site']['beds'][0]['plants']['holes'], [[1, 1, 0.5]])

    def test_argyle_remove_and_move_bed_plant_and_refusals(self):
        from services.agent_tools_v2 import handle_house_design
        actor = {'id': 'parent-test', 'role': 'parent'}
        def run(edit):
            return handle_house_design({'action': 'edit', 'edit': edit}, actor=actor)
        # Refusal when bed has no mix
        res = run(dict(op='remove_bed_plant', list='beds', id='bed-test', at=[4, 4]))
        self.assertEqual(res['status'], 'error')
        self.assertIn('mix', res['message'].lower())
        res = run(dict(op='move_bed_plant', list='beds', id='bed-test', to=[4, 4]))
        self.assertEqual(res['status'], 'error')
        self.assertIn('mix', res['message'].lower())

        # list_plant_mixes includes row id
        listed = run({'op': 'list_plant_mixes'})
        row_id = self.mix['rows'][0]['id']
        self.assertTrue(any(r['id'] == row_id for m in listed['mixes'] if m['id'] == self.mix['id'] for r in m['rows']))

        # Assign mix
        self.assertEqual(run(self.set_mix())['status'], 'ok')
        before_remove = store.current_id()

        # Refusal when point is outside bed
        out = run(dict(op='remove_bed_plant', list='beds', id='bed-test', at=[50, 50]))
        self.assertEqual(out['status'], 'error')
        self.assertIn('inside', out['message'].lower())
        out = run(dict(op='move_bed_plant', list='beds', id='bed-test', to=[50, 50]))
        self.assertEqual(out['status'], 'error')
        self.assertIn('inside', out['message'].lower())

        # Point-based remove adds hole with default 1.5 ft radius
        out = run(dict(op='remove_bed_plant', list='beds', id='bed-test', at=[3, 3]))
        self.assertEqual(out['status'], 'ok', out)
        self.assertEqual(store.current_model()['site']['beds'][0]['plants']['holes'], [[3, 3, 1.5]])
        store.revert(before_remove)
        self.assertNotIn('holes', store.current_model()['site']['beds'][0]['plants'])

        # Move generated plant by point without row is refused (S3)
        out = run(dict(op='move_bed_plant', list='beds', id='bed-test', **{'from': [2, 2], 'to': [6, 7]}))
        self.assertEqual(out['status'], 'error')
        self.assertEqual(out['message'], 'Say which row of the mix this plant is from (list_plant_mixes shows row ids).')

        # Move generated plant by point (derives size from row defaults, writes pin.from and NO hole)
        out = run(dict(op='move_bed_plant', list='beds', id='bed-test', **{'from': [2, 2], 'to': [6, 7], 'row': row_id}))
        self.assertEqual(out['status'], 'ok', out)
        plants = store.current_model()['site']['beds'][0]['plants']
        self.assertEqual(plants.get('holes', []), [])
        self.assertEqual(len(plants['pins']), 1)
        self.assertEqual(plants['pins'][0]['at'], [6, 7])
        self.assertEqual(plants['pins'][0]['row'], row_id)
        self.assertEqual(plants['pins'][0]['size'], [2.0, 2.0, 2.0])
        self.assertEqual(plants['pins'][0]['from'][:2], [2, 2])
        self.assertAlmostEqual(plants['pins'][0]['from'][2], 1.0, places=6)

        # Move existing pin by from point without row succeeds (hits the pin and keeps its from)
        out = run(dict(op='move_bed_plant', list='beds', id='bed-test', **{'from': [6, 7], 'to': [5, 6]}))
        self.assertEqual(out['status'], 'ok', out)
        self.assertEqual(store.current_model()['site']['beds'][0]['plants']['pins'][0]['at'], [5, 6])
        self.assertEqual(store.current_model()['site']['beds'][0]['plants']['pins'][0]['from'][:2], [2, 2])

        # Move existing pin by key updates that pin in place and keeps its from
        out = run(dict(op='move_bed_plant', list='beds', id='bed-test', key='pin:0', to=[7, 8], rotation=45))
        self.assertEqual(out['status'], 'ok', out)
        plants = store.current_model()['site']['beds'][0]['plants']
        self.assertEqual(len(plants['pins']), 1)
        self.assertEqual(plants['pins'][0]['at'], [7, 8])
        self.assertEqual(plants['pins'][0]['rotation'], 45)
        self.assertEqual(plants['pins'][0]['from'][:2], [2, 2])

        # Remove existing pin by key removes that pin and turns its from into a hole
        out = run(dict(op='remove_bed_plant', list='beds', id='bed-test', key='pin:0'))
        self.assertEqual(out['status'], 'ok', out)
        plants = store.current_model()['site']['beds'][0]['plants']
        self.assertEqual(plants['pins'], [])
        self.assertEqual(len(plants['holes']), 1)
        self.assertEqual(plants['holes'][0][:2], [2, 2])

        # Remove existing pin by point at also turns its from into a hole
        out = run(dict(op='move_bed_plant', list='beds', id='bed-test', **{'from': [3, 3], 'to': [8, 2], 'row': row_id}))
        self.assertEqual(out['status'], 'ok', out)
        out = run(dict(op='remove_bed_plant', list='beds', id='bed-test', at=[8, 2]))
        self.assertEqual(out['status'], 'ok', out)
        plants = store.current_model()['site']['beds'][0]['plants']
        self.assertEqual(plants['pins'], [])
        self.assertEqual([h[:2] for h in plants['holes']], [[2, 2], [3, 3]])

        # _bed_plants validation keeps valid from and drops pins with invalid from
        from services import twin_plan
        cand = {'plants': {'mix': self.mix['id'], 'seed': 1, 'pins': [
            dict(row=row_id, at=[5, 5], size=[2, 2, 2], rotation=0, seed=1, extra='x', **{'from': [1, 1, 1.5]}),
            dict(row=row_id, at=[6, 6], size=[2, 2, 2], rotation=0, seed=2, **{'from': [1, 1, 0.01]}),
        ]}}
        notes = []
        twin_plan._bed_plants(cand, notes)
        self.assertEqual(len(cand['plants']['pins']), 1)
        self.assertEqual(cand['plants']['pins'][0], dict(row=row_id, at=[5, 5], size=[2, 2, 2], rotation=0, seed=1, **{'from': [1, 1, 1.5]}))
        self.assertTrue(any('pins' in n for n in notes))

    def test_add_site_shape_bed_paste_preserves_plants_and_mix_change_drops_orphan_pins(self):
        row_id = self.mix['rows'][0]['id']
        plants = dict(mix=self.mix['id'], seed=13, fill=0.6, holes=[[22, 22, 1.0]],
                      pins=[dict(row=row_id, at=[24, 24], size=[2, 2, 2], rotation=30, seed=5, **{'from': [21, 21, 1.25]})])
        pasted, _ = ops.apply(store.current_model(), dict(
            op='add_site_shape', list='beds', id='bed-pasted',
            polygon=[[20, 20], [26, 20], [26, 26], [20, 26]], plants=plants))
        saved_bed = next(b for b in pasted['site']['beds'] if b['id'] == 'bed-pasted')
        self.assertEqual(saved_bed['plants'], plants)
        with self.assertRaises(ValueError):
            ops.apply(store.current_model(), dict(
                op='add_site_shape', list='beds', id='bed-bad',
                polygon=[[20, 20], [26, 20], [26, 26], [20, 26]], plants={'mix': 'mix-missing'}))
        other = mixes.create(dict(name='Other mix', rows=[dict(plant={'preset': 'Bush 2'})]), 'test')
        switched, words = ops.apply(pasted, dict(op='set_bed_plants', list='beds', id='bed-pasted', plants={'mix': other['id']}))
        switched_bed = next(b for b in switched['site']['beds'] if b['id'] == 'bed-pasted')
        self.assertEqual(switched_bed['plants']['pins'], [])
        self.assertIn('Dropped 1 moved plants whose row is no longer in the mix.', words)


if __name__ == '__main__': unittest.main()
