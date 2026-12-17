"""Household species through storage, HTTP, placement and lighting identity."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_twin_ha_routes import Ctx, _house, ts
from services import auth, twin_edit, twin_model_ops, twin_objects, twin_plants
from services.twin_lighting_rev import lighting_fingerprint

API = '/api/house/editor/plants'
VIEW = '/api/house/twin/plants'


def fields(**change):
    return dict(name='  Garden oak  ', kind='tree', season='deciduous',
                base='Oak Medium', options={'leaves': {'count': 500}}, **change)


class Plants(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='twin_plants_')
        self.addCleanup(self.temp.cleanup)
        self.data = patch.object(ts, 'DATA_DIR', self.temp.name)
        self.data.start()
        self.addCleanup(self.data.stop)

    def test_store_roundtrip_validation_and_revisions(self):
        self.assertEqual(twin_plants.catalogue(), {'revision': 0, 'species': []})
        row = twin_plants.create(fields(), 'parent-test')
        pid = row['id']
        self.assertRegex(pid, r'^plant-[0-9a-f]{12}$')
        self.assertEqual(row['name'], 'Garden oak')
        self.assertEqual(row['options'], {'leaves': {'count': 100}})
        self.assertEqual((row['revision'], row['archived'], row['by']), (1, False, 'parent-test'))
        self.assertEqual(datetime.fromisoformat(row['created']).utcoffset().total_seconds(), 0)
        self.assertEqual(row['created'], row['updated'])
        path = Path(self.temp.name) / 'plants' / f'{pid}.json'
        self.assertEqual(json.loads(path.read_text(encoding='utf8')), row)
        row['options']['leaves']['count'] = 1
        self.assertEqual(twin_plants.get(pid)['options']['leaves']['count'], 100)
        changed = twin_plants.update(pid, {'name': 'Z oak', 'options': {'branch': {'levels': 2.6}}}, 'second-parent')
        self.assertEqual(changed['options'], {'branch': {'levels': 3}})
        self.assertEqual((changed['revision'], changed['by']), (2, 'second-parent'))
        self.assertEqual(changed['created'], row['created'])
        copy = twin_plants.duplicate(pid, 'parent-test')
        self.assertNotEqual(copy['id'], pid)
        self.assertEqual((copy['name'], copy['revision'], copy['archived']), ('Z oak copy', 1, False))
        self.assertEqual(copy['options'], changed['options'])
        twin_plants.update(pid, {'archived': True}, 'parent-test')
        self.assertEqual(twin_plants.catalogue()['species'], [copy])
        self.assertEqual(len(twin_plants.catalogue(True)['species']), 2)
        twin_plants.update(pid, {'archived': False, 'name': 'A' * 60}, 'parent-test')
        self.assertEqual(len(twin_plants.duplicate(pid, 'parent-test')['name']), 60)
        self.assertEqual(twin_plants.catalogue()['revision'], 6)
        self.assertEqual([r['name'] for r in twin_plants.catalogue()['species']],
                         sorted(r['name'] for r in twin_plants.catalogue()['species']))
        before = twin_plants.catalogue(True)
        for change in ({'name': ''}, {'name': ' '}, {'name': 'a' * 61}, {'name': 1},
                       {'kind': 'grass'}, {'kind': []}, {'season': None}, {'base': '../oak'},
                       {'base': []}, {'options': []}, {'options': {'leaves': {'type': 'fake'}}},
                       {'options': {'unknown': 1}}, {'archived': 1}, {'revision': 2}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                twin_plants.update(pid, change, 'parent-test')
        with self.assertRaises(ValueError):
            twin_plants.update(pid, {'options': {'leaves': {'size': 10 ** 400}}}, 'parent-test')
        for missing in ('missing', 'revision', 'plant-missing'):
            with self.assertRaises(KeyError):
                twin_plants.get(missing)
        for bad in (None, [], {}, {'name': 'only a name'}, {**fields(), 'archived': True}):
            with self.subTest(create=bad), self.assertRaises(ValueError):
                twin_plants.create(bad, 'parent-test')
        for bad in (None, [], {'unknown': True}):
            with self.assertRaises(ValueError):
                twin_plants.update(pid, bad, 'parent-test')
        for missing in ('plant-000000000000', '../outside', ''):
            for call in (lambda: twin_plants.get(missing),
                         lambda: twin_plants.update(missing, {}, 'parent-test'),
                         lambda: twin_plants.duplicate(missing, 'parent-test')):
                with self.assertRaises((KeyError, ValueError)):
                    call()
        self.assertEqual(twin_plants.catalogue(True), before)
        self.assertFalse(list(path.parent.glob('*.tmp')))

    def test_concurrent_writes_keep_both_revision_counters(self):
        row = twin_plants.create(fields(), 'parent-test')
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: twin_plants.update(row['id'], {'name': f'Oak {i}'}, 'parent-test'), range(12)))
        self.assertEqual(twin_plants.get(row['id'])['revision'], 1)
        self.assertEqual(twin_plants.catalogue()['revision'], 13)

    def test_failed_atomic_replace_keeps_record_and_revision(self):
        row = twin_plants.create(fields(), 'parent-test')
        before = twin_plants.catalogue(True)
        with patch.object(twin_plants.os, 'replace', side_effect=OSError('disk refused')):
            with self.assertRaisesRegex(ValueError, 'could not be saved'):
                twin_plants.update(row['id'], {'name': 'Unsaved'}, 'parent-test')
        self.assertEqual(twin_plants.catalogue(True), before)
        self.assertFalse(list((Path(self.temp.name) / 'plants').glob('*.tmp')))

    def test_base_is_fixed_and_only_visual_changes_bump_record(self):
        row = twin_plants.create(fields(), 'parent-test')
        pid = row['id']
        with self.assertRaisesRegex(ValueError, 'base'):
            twin_plants.update(pid, {'base': 'Bush 1'}, 'parent-test')
        self.assertEqual(twin_plants.get(pid), row)
        self.assertEqual(twin_plants.catalogue()['revision'], 1)
        for change in ({'name': 'Renamed'}, {'archived': True}, {'archived': False},
                       {'base': row['base']}, {'options': row['options']}, {}):
            self.assertEqual(twin_plants.update(pid, change, 'parent-test')['revision'], 1)
        self.assertEqual(twin_plants.catalogue()['revision'], 7)
        for revision, change in enumerate(({'kind': 'shrub'}, {'season': 'evergreen'},
                                          {'options': {}}), start=2):
            self.assertEqual(twin_plants.update(pid, change, 'parent-test')['revision'], revision)

    def test_catalogue_skips_corrupt_record_and_http_still_reads(self):
        row = twin_plants.create(fields(), 'parent-test')
        (Path(self.temp.name) / 'plants' / 'plant-broken.json').write_text('{broken', encoding='utf8')
        with self.assertLogs('services.twin_plants', level='WARNING'):
            self.assertEqual(twin_plants.catalogue()['species'], [row])
        with Ctx(available=False) as c:
            with self.assertLogs('services.twin_plants', level='WARNING'):
                response = c.client.get(VIEW, headers=c.panel)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['species'], {row['id']: row})

    def test_catalogue_revision_is_published_before_record(self):
        row = twin_plants.create(fields(), 'parent-test')
        publish = twin_plants._json
        writes = []
        def fail_record(path, value):
            writes.append(path.name)
            if path.name != 'revision.json':
                raise ValueError('record write interrupted')
            return publish(path, value)
        with patch.object(twin_plants, '_json', side_effect=fail_record):
            with self.assertRaisesRegex(ValueError, 'interrupted'):
                twin_plants.update(row['id'], {'name': 'Unsaved'}, 'parent-test')
        self.assertEqual(writes, ['revision.json', row['id'] + '.json'])
        self.assertEqual(twin_plants.get(row['id']), row)
        self.assertEqual(twin_plants.catalogue()['revision'], 2)

    def test_http_parent_gate_viewer_archive_library_and_notifications(self):
        import main
        with Ctx(available=False) as c:
            def write(method, url, body):
                main.LAST_UPDATE_TIME = 0
                response = c.client.request(method, url, headers=c.mum, json=body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertGreater(main.LAST_UPDATE_TIME, 0)
                return response.json()
            row = write('POST', API, fields())
            pid = row['id']
            copy = write('POST', f'{API}/{pid}/duplicate', {})
            self.assertNotEqual(copy['id'], pid)
            listing = c.client.get('/api/house/editor/library', headers=c.mum).json()
            self.assertIn(dict(id=pid, name=row['name'], kind='tree', species=True,
                               revision=1, base='Oak Medium'), listing['items'])
            row = write('PATCH', f'{API}/{pid}', {'archived': True})
            main.LAST_UPDATE_TIME = 0
            cat = c.client.get(API, headers=c.mum).json()
            self.assertEqual(cat, twin_plants.catalogue(True))
            listing = c.client.get('/api/house/editor/library', headers=c.mum).json()
            self.assertNotIn(pid, [item['id'] for item in listing['items']])
            for headers in (c.kid, c.panel, c.mum):
                response = c.client.get(VIEW, headers=headers)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {'revision': cat['revision'],
                    'species': {r['id']: r for r in cat['species']}})
                self.assertTrue(response.json()['species'][pid]['archived'])
            for method, path in (('GET', API), ('POST', API), ('PATCH', f'{API}/{pid}'),
                                 ('POST', f'{API}/{pid}/duplicate')):
                for headers in (c.kid, c.panel, c.visitor, {}):
                    response = c.client.request(method, path, headers=headers, json=fields())
                    self.assertIn(response.status_code, (401, 403), response.text)
                self.assertEqual(auth.resolve(method, path.replace(pid, '{plant_id}')), auth.PARENTS)
            self.assertEqual(auth.resolve('GET', VIEW), auth.WALL_OR_SERVICE)
            for method, path, body, status in (
                ('POST', API, {**fields(), 'name': ''}, 400),
                ('PATCH', f'{API}/{pid}', {'unknown': 1}, 400),
                ('PATCH', f'{API}/{pid}', {'base': 'Bush 1'}, 400),
                ('PATCH', f'{API}/plant-000000000000', {'name': 'Missing'}, 404),
                ('POST', f'{API}/plant-000000000000/duplicate', {}, 404)):
                response = c.client.request(method, path, headers=c.mum, json=body)
                self.assertEqual(response.status_code, status, response.text)
                self.assertIsInstance(response.json()['error'], str)
            self.assertEqual(main.LAST_UPDATE_TIME, 0, 'reads and refused writes must not notify')
            with patch.object(twin_plants, 'catalogue', side_effect=ValueError('The plant library could not be read.')):
                response = c.client.get(API, headers=c.mum)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'error': 'The plant library could not be read.'})
            write('PATCH', f'{API}/{pid}', {'archived': False})

    def test_placement_and_species_edits_preserve_compose_overrides(self):
        tree = twin_plants.create(fields(), 'parent-test')
        shrub = twin_plants.create({**fields(), 'name': 'Hedge', 'kind': 'shrub', 'base': 'Bush 1'}, 'parent-test')
        model = _house()
        for row, height in ((tree, 25), (shrub, 4)):
            model, _ = twin_model_ops.apply(model, {'op': 'add_site_item', 'list': 'planting',
                                                   'asset': row['id'], 'at': [1, 2]})
            piece = model['site']['planting'][-1]
            self.assertEqual({k: piece[k] for k in ('species', 'preset', 'kind', 'height')},
                             dict(species=row['id'], preset=row['base'], kind=row['kind'], height=height))
            self.assertIn(piece['seed'], (1000, 1001, 1002))
        original = deepcopy(model)
        twin_plants.update(tree['id'], {'archived': True}, 'parent-test')
        for asset in (tree['id'], 'plant-000000000000', 'unknown'):
            with self.assertRaisesRegex(twin_model_ops.Refused, 'Choose a plant from the library'):
                twin_model_ops.apply(model, {'op': 'add_site_item', 'list': 'planting', 'asset': asset, 'at': [1, 2]})
        self.assertEqual(model, original)
        piece = model['site']['planting'][-1]
        piece['by'] = 'compose'
        self.assertIn('species', twin_objects.fields(piece, 'planting'))
        changed, _ = twin_edit.apply_model(model, {'op': 'set_object', 'list': 'planting',
            'id': piece['id'], 'properties': {'species': tree['id']}})
        edited = changed['site']['planting'][-1]
        self.assertEqual((edited['species'], edited['preset']), (tree['id'], tree['base']))
        overrides = changed['site']['compose_overrides']['properties'][piece['id']]
        self.assertEqual((overrides['species'], overrides['preset']), (tree['id'], tree['base']))
        cleared, _ = twin_edit.apply_model(changed, {'op': 'set_object', 'list': 'planting',
            'id': piece['id'], 'properties': {'species': None}})
        self.assertIsNone(cleared['site']['planting'][-1].get('species'))
        self.assertEqual(cleared['site']['planting'][-1]['preset'], tree['base'])
        for value in ('plant-000000000000', [], 3):
            before = deepcopy(edited)
            with self.assertRaises(ValueError):
                twin_objects.update(edited, {'species': value}, 'planting')
            self.assertEqual(edited, before)
        # Combining a species edit with ordinary properties preserves both.
        for props in ({'species': shrub['id'], 'height': 7},
                      {'height': 8, 'species': shrub['id']}):
            twin_objects.update(edited, props, 'planting')
            self.assertEqual(edited['preset'], shrub['base'])
            self.assertEqual(edited['height'], props['height'])

    def test_generated_species_survives_normalization_and_recompose(self):
        from test_twin_compose import _plan, KIT
        from services import twin_compose, twin_plan
        plan, _ = twin_compose.compose(_plan(), KIT, seed=7)
        piece = next(p for p in plan['site']['planting'] if p.get('by') == 'compose')
        row = twin_plants.create({**fields(), 'base': piece['preset']}, 'parent-test')
        before = deepcopy(plan)
        twin_objects.update(piece, {'species': row['id']}, 'planting')
        changed = twin_plan.record_compose_overrides(before, plan)
        properties = changed['site']['compose_overrides']['properties'][piece['id']]
        self.assertEqual(properties, {'species': row['id'], 'preset': row['base']})
        normalized, _ = twin_plan.normalize(changed)
        self.assertEqual(normalized['site']['compose_overrides']['properties'][piece['id']], properties)
        recomposed, _ = twin_compose.compose(normalized, KIT, seed=7)
        kept = next(p for p in recomposed['site']['planting'] if p['id'] == piece['id'])
        self.assertEqual((kept['species'], kept['preset']), (row['id'], row['base']))

    def test_fingerprint_tracks_only_referenced_revisions_and_missing_species(self):
        row = twin_plants.create(fields(), 'parent-test')
        other = twin_plants.create({**fields(), 'name': 'Unrelated'}, 'parent-test')
        model = {'site': {'planting': [{'preset': row['base'], 'species': row['id']},
                                       {'preset': row['base'], 'species': row['id']}]}}
        before = deepcopy(model)
        first = lighting_fingerprint(model)
        revision = twin_plants.get(row['id'])['revision']
        twin_plants.update(row['id'], {'name': 'Renamed oak'}, 'parent-test')
        self.assertEqual(twin_plants.get(row['id'])['revision'], revision)
        self.assertEqual(lighting_fingerprint(model), first)
        twin_plants.update(other['id'], {'name': 'Unrelated edit'}, 'parent-test')
        self.assertEqual(lighting_fingerprint(model), first)
        twin_plants.update(row['id'], {'options': {'leaves': {'count': 1}}}, 'parent-test')
        second = lighting_fingerprint(model)
        self.assertNotEqual(second, first)
        twin_plants.update(row['id'], {'archived': True}, 'parent-test')
        self.assertEqual(lighting_fingerprint(model), second)
        (Path(self.temp.name) / 'plants' / f"{row['id']}.json").unlink()
        missing = lighting_fingerprint(model)
        self.assertNotEqual(missing, second)
        self.assertEqual(missing, lighting_fingerprint(deepcopy(model)))
        self.assertEqual(model, before)


if __name__ == '__main__':
    unittest.main()
