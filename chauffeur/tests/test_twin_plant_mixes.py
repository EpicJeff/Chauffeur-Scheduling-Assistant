"""Planting mixes: persistence, validation, real routes and bed read contracts."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import marshal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_twin_ha_routes import Ctx, ts
from services import auth, twin_imports, twin_plan, twin_plants, twin_plant_mixes as mixes
from services.twin_lighting_rev import _canonical, lighting_fingerprint

API = '/api/house/editor/plant-mixes'
VIEW = '/api/house/twin/plant-mixes'
ROOT = Path(__file__).resolve().parents[1]


def row(**changes):
    return dict(plant={'preset': 'Bush 1'}, **changes)


class Mixes(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='twin_plant_mixes_')
        self.addCleanup(self.temp.cleanup)
        data = patch.object(ts, 'DATA_DIR', self.temp.name)
        data.start()
        self.addCleanup(data.stop)

    def create(self, **changes):
        return mixes.create(dict(name='  Shade border  ', rows=[row()], **changes), 'parent-test')

    def test_roundtrip_defaults_duplicate_and_revisions(self):
        self.assertEqual(mixes.catalogue(), {'revision': 0, 'mixes': []})
        record = self.create()
        mid = record['id']
        self.assertRegex(mid, r'^mix-[0-9a-f]{12}$')
        self.assertRegex(record['rows'][0]['id'], r'^r-[0-9a-f]{8}$')
        self.assertEqual(record['name'], 'Shade border')
        self.assertEqual((record['fill'], record['inset_ft']), (.8, .5))
        table = json.loads((ROOT / 'static/twin/plant_mix_fields.json').read_text(encoding='utf8'))
        for field in table['row_fields']:
            self.assertEqual(record['rows'][0][field['path']], field['default'])
        self.assertEqual((record['revision'], record['archived'], record['by']), (1, False, 'parent-test'))
        self.assertEqual(datetime.fromisoformat(record['created']).utcoffset().total_seconds(), 0)
        self.assertEqual(record['created'], record['updated'])
        path = Path(self.temp.name) / 'plant_mixes' / f'{mid}.json'
        self.assertEqual(json.loads(path.read_text(encoding='utf8')), record)
        for change in ({'name': 'New name'}, {'archived': True}, {'archived': False},
                       {'rows': record['rows']}, {'fill': .8, 'inset_ft': .5}, {}):
            self.assertEqual(mixes.update(mid, change, 'second-parent')['revision'], 1)
        for revision, change in enumerate(({'fill': .9}, {'inset_ft': 1}, {'rows': []}), 2):
            updated = mixes.update(mid, change, 'second-parent')
            self.assertEqual(updated['revision'], revision)
            self.assertEqual(updated['created'], record['created'])
            self.assertEqual(updated['by'], 'second-parent')
        copied = mixes.duplicate(mid, 'parent-test')
        self.assertNotEqual(copied['id'], mid)
        self.assertEqual((copied['name'], copied['revision'], copied['archived']), ('New name copy', 1, False))
        self.assertEqual(copied['rows'], [])
        mixes.archive(mid, True, 'parent-test')
        self.assertEqual(mixes.catalogue()['mixes'], [copied])
        self.assertEqual(len(mixes.catalogue(True)['mixes']), 2)
        self.assertEqual(mixes.catalogue()['revision'], 12)
        copied['fill'] = 0
        self.assertEqual(mixes.get(copied['id'])['fill'], .9)
        # Row identity survives edits and duplication.
        original = self.create()
        self.assertEqual(mixes.duplicate(original['id'], 'parent-test')['rows'], original['rows'])
        self.assertEqual(mixes.create({'name': 'Empty'}, 'parent-test')['rows'], [])

    def test_every_numeric_clamp_pair_swap_and_type_refusal(self):
        record = self.create()
        table = json.loads((ROOT / 'static/twin/plant_mix_fields.json').read_text(encoding='utf8'))
        for group in ('mix_fields', 'row_fields'):
            for field in table[group]:
                key = field['path']
                def update(value):
                    change = {key: value} if group == 'mix_fields' else {'rows': [row(**{key: value})]}
                    out = mixes.update(record['id'], change, 'parent-test')
                    return out[key] if group == 'mix_fields' else out['rows'][0][key]
                if 'min' in field:
                    if field.get('pair'):
                        self.assertEqual(update([field['max'] + 100, field['min'] - 100]),
                                         [field['min'], field['max']])
                        for bad in ([], [1], [1, 2, 3], '1,2', [True, 2], [1, None], [1, float('inf')]):
                            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                                update(bad)
                    else:
                        self.assertEqual(update(field['min'] - 100), field['min'])
                        self.assertEqual(update(field['max'] + 100), field['max'])
                    for bad in (None, True, '1', {}, float('nan'), float('inf'), 10 ** 400):
                        value = [bad, 2] if field.get('pair') else bad
                        with self.subTest(key=key, bad=str(bad)), self.assertRaises(ValueError):
                            update(value)
                else:
                    for bad in (None, 1, [], 'invalid'):
                        with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                            update(bad)
        out = mixes.update(record['id'], {'rows': [row(clump=[3.6, 1.1])]}, 'parent-test')
        self.assertEqual(out['rows'][0]['clump'], [1, 4])
        self.assertTrue(all(type(v) is int for v in out['rows'][0]['clump']))

    def test_plant_references_and_all_structural_refusals(self):
        species = twin_plants.create({'name': 'Test oak', 'kind': 'tree', 'season': 'deciduous',
                                      'base': 'Oak Medium'}, 'parent-test')
        asset = 'import-' + 'a' * 32
        folder = twin_imports.root() / asset
        folder.mkdir(parents=True)
        meta = folder / twin_imports.META
        meta.write_text(json.dumps({'id': asset, 'kind': 'plant'}), encoding='utf8')
        record = mixes.create({'name': 'Three kinds', 'rows': [row(), {'plant': {'species': species['id']}},
                                                              {'plant': {'asset': asset}}]}, 'parent-test')
        self.assertEqual(len(record['rows']), 3)
        mid = record['id']
        bad_refs = (None, [], {}, {'preset': 'Unknown'}, {'preset': []},
                    {'species': 'plant-missing'}, {'species': []}, {'asset': 'import-missing'},
                    {'asset': []}, {'preset': 'Bush 1', 'species': species['id']},
                    {'preset': 'Bush 1', 'extra': 1}, {'unknown': 'Bush 1'})
        for ref in bad_refs:
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                mixes.update(mid, {'rows': [{'plant': ref}]}, 'parent-test')
        meta.write_text(json.dumps({'kind': 'furniture'}), encoding='utf8')
        with self.assertRaises(ValueError):
            mixes.update(mid, {'rows': [{'plant': {'asset': asset}}]}, 'parent-test')
        for change in (None, [], {'unknown': 1}, {'revision': 8}, {'name': ''}, {'name': ' '},
                       {'name': 'a' * 61}, {'name': 1}, {'archived': 1}, {'rows': None}, {'rows': {}},
                       {'rows': [row()] * 13}, {'rows': [None]}, {'rows': [{}]},
                       {'rows': [row(extra=1)]}, {'rows': [row(id='bad')]}, {'rows': [row(id=1)]},
                       {'rows': [row(id='r-1234abcd'), row(id='r-1234abcd')]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                mixes.update(mid, change, 'parent-test')
        for bad in (None, [], {}, {'rows': []}, {'name': 'Okay', 'archived': True}):
            with self.assertRaises(ValueError):
                mixes.create(bad, 'parent-test')
        for bad in ('../outside', '', None, 'revision', 'mix-000000000000'):
            for call in (lambda: mixes.get(bad), lambda: mixes.update(bad, {}, 'parent-test'),
                         lambda: mixes.duplicate(bad, 'parent-test')):
                with self.assertRaises((KeyError, ValueError)):
                    call()
        self.assertEqual(mixes.get(mid), record)
        self.assertEqual(mixes.catalogue()['revision'], 1)

    def test_concurrent_publish_and_atomic_write_failure(self):
        record = self.create()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: mixes.update(record['id'], {'name': f'Mix {i}'}, 'parent-test'), range(12)))
        self.assertEqual(mixes.get(record['id'])['revision'], 1)
        self.assertEqual(mixes.catalogue()['revision'], 13)
        before = mixes.catalogue(True)
        with patch.object(mixes.os, 'replace', side_effect=OSError('disk refused')):
            with self.assertRaisesRegex(ValueError, 'saved'):
                mixes.update(record['id'], {'fill': 1}, 'parent-test')
        self.assertEqual(mixes.catalogue(True), before)
        self.assertFalse(list(mixes.root().glob('*.tmp')))
        (mixes.root() / 'mix-broken.json').write_text('{broken', encoding='utf8')
        with self.assertLogs('services.twin_plant_mixes', level='WARNING'):
            self.assertEqual(mixes.catalogue(True), before)

    def test_http_auth_errors_and_notifications(self):
        import main
        with Ctx(available=False) as c:
            c.extra['service_token'] = 'test-mix-service'
            c.extra['service_local_grace'] = False
            def write(method, path, body):
                main.LAST_UPDATE_TIME = 0
                response = c.client.request(method, path, headers=c.mum, json=body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertGreater(main.LAST_UPDATE_TIME, 0)
                return response.json()
            record = write('POST', API, {'name': 'Route mix', 'rows': [row()]})
            mid = record['id']
            write('POST', f'{API}/{mid}/duplicate', {})
            write('PATCH', f'{API}/{mid}', {'archived': True})
            main.LAST_UPDATE_TIME = 0
            catalogue = mixes.catalogue(True)
            self.assertEqual(c.client.get(API, headers=c.mum).json(), catalogue)
            for headers in (c.mum, c.kid, c.visitor, c.panel, {'x-service-token': 'test-mix-service'}):
                response = c.client.get(VIEW, headers=headers)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {'revision': catalogue['revision'],
                                 'mixes': {r['id']: r for r in catalogue['mixes']}})
            for headers in ({},):
                self.assertIn(c.client.get(VIEW, headers=headers).status_code, (401, 403))
            for method, path in (('GET', API), ('POST', API), ('PATCH', f'{API}/{mid}'),
                                 ('POST', f'{API}/{mid}/duplicate')):
                for headers in (c.kid, c.panel, c.visitor, {}, {'x-service-token': 'test-mix-service'}):
                    response = c.client.request(method, path, headers=headers, json={'name': 'Refused'})
                    self.assertIn(response.status_code, (401, 403), response.text)
                self.assertEqual(auth.resolve(method, path.replace(mid, '{mix_id}')), auth.PARENTS)
            self.assertEqual(auth.resolve('GET', VIEW), auth.WALL_OR_SERVICE)
            self.assertIn(('GET', VIEW), auth.RUNNER_ROUTES)
            for method, path, body, status in (
                ('POST', API, {'name': ''}, 400), ('PATCH', f'{API}/{mid}', {'unknown': 1}, 400),
                ('PATCH', f'{API}/mix-000000000000', {}, 404),
                ('POST', f'{API}/mix-000000000000/duplicate', {}, 404)):
                response = c.client.request(method, path, headers=c.mum, json=body)
                self.assertEqual(response.status_code, status, response.text)
                self.assertIsInstance(response.json()['error'], str)
            with patch.object(mixes, 'catalogue', side_effect=ValueError('The mix library could not be read.')):
                self.assertEqual(c.client.get(API, headers=c.mum).status_code, 400)
            self.assertEqual(main.LAST_UPDATE_TIME, 0)

    def test_bed_cleaning_keeps_bed_and_adds_notes(self):
        def clean(plants):
            model = {'units': 'ft', 'site': {'lot': [[0, 0], [20, 0], [20, 20]],
                              'beds': [{'id': 'bed', 'polygon': [[0, 0], [10, 0], [10, 10]], 'plants': plants}]}}
            original = deepcopy(model)
            normalized, notes = twin_plan.normalize(model)
            self.assertEqual(model, original)
            self.assertEqual(len(normalized['site']['beds']), 1)
            return normalized['site']['beds'][0], notes
        for bad in (None, [], 'mix-test', {}, {'mix': 1}, {'mix': '../mix-test'}, {'mix': 'mix-'}):
            bed, notes = clean(bad)
            self.assertNotIn('plants', bed)
            self.assertTrue(any('plants' in note for note in notes), notes)
        pin = {'row': 'r-1234abcd', 'at': [3, 4], 'size': [2, 3, 4], 'rotation': 23.5, 'seed': 6}
        plants = {'mix': 'mix-example_1', 'seed': 2147483647, 'holes': [[2, 3, .1], [4, 5, 20]], 'pins': [pin]}
        self.assertEqual(clean(plants)[0]['plants'], plants)
        self.assertEqual(clean({'mix': 'mix-test'})[0]['plants']['seed'], 1)
        for bad in (-1, 2147483648, True, 2.5, None):
            self.assertEqual(clean({'mix': 'mix-test', 'seed': bad})[0]['plants']['seed'], 1)
        bad_holes = (None, [], [1, 2], [1, 2, .09], [1, 2, 20.1], [True, 2, 1],
                     [1, float('inf'), 2], [10 ** 400, 2, 1])
        bad_pins = (None, {}, {**pin, 'row': 1}, {**pin, 'at': [1]}, {**pin, 'size': [1, 2]},
                    {**pin, 'size': [.19, 2, 3]}, {**pin, 'size': [1, 2, 61]},
                    {**pin, 'rotation': float('nan')}, {**pin, 'rotation': 10 ** 400},
                    {**pin, 'at': [10 ** 400, 0]}, {**pin, 'seed': True}, {**pin, 'seed': -1})
        bed, notes = clean({'mix': 'mix-test', 'holes': [*bad_holes, [1, 2, 1]], 'pins': [*bad_pins, pin]})
        self.assertEqual(bed['plants']['holes'], [[1, 2, 1]])
        self.assertEqual(bed['plants']['pins'], [pin])
        self.assertTrue(any('holes' in n for n in notes))
        self.assertTrue(any('pins' in n for n in notes))
        for key, entry in (('holes', [1, 2, 1]), ('pins', pin)):
            bed, notes = clean({'mix': 'mix-test', key: [entry] * 502})
            self.assertEqual(len(bed['plants'][key]), 502)
            self.assertFalse(any(key in n for n in notes))
            bed, notes = clean({'mix': 'mix-test', key: 'invalid'})
            self.assertEqual(bed['plants'][key], [])
            self.assertTrue(any(key in n for n in notes))

    def test_lighting_legacy_identity_and_referenced_mix_revisions(self):
        plain = {'site': {'beds': [{'polygon': [[0, 0], [2, 0], [2, 2]]}]}}
        legacy = hashlib.sha256(b'twin-lighting-1\0' + marshal.dumps(_canonical(plain, 'model'), 2)).hexdigest()[:32]
        self.assertEqual(lighting_fingerprint(plain), legacy)
        record = self.create()
        other = self.create()
        model = deepcopy(plain)
        model['site']['beds'][0]['plants'] = {'mix': record['id']}
        before = deepcopy(model)
        first = lighting_fingerprint(model)
        mixes.update(record['id'], {'name': 'Renamed', 'archived': True}, 'parent-test')
        mixes.update(other['id'], {'fill': .1}, 'parent-test')
        self.assertEqual(lighting_fingerprint(model), first)
        mixes.update(record['id'], {'fill': .1}, 'parent-test')
        second = lighting_fingerprint(model)
        self.assertNotEqual(second, first)
        (mixes.root() / f"{record['id']}.json").unlink()
        self.assertNotEqual(lighting_fingerprint(model), second)
        self.assertEqual(lighting_fingerprint(model), lighting_fingerprint(deepcopy(model)))
        self.assertEqual(model, before)

    def test_lighting_malformed_mix_records(self):
        record = self.create()
        model = {'site': {'beds': [{'plants': {'mix': record['id']}}]}}
        path = mixes.root() / (record['id'] + '.json')
        for bad in (None, [], {**record, 'rows': None}, {**record, 'rows': {}},
                    {**record, 'rows': [None, [], {'plant': None}, {'plant': []},
                                                  {'plant': {'species': 12}}]}):
            with self.subTest(bad=bad):
                path.write_text(json.dumps(bad), encoding='utf8')
                self.assertEqual(lighting_fingerprint(model), lighting_fingerprint(model))

    def test_lighting_mix_species_revisions(self):
        species = twin_plants.create({'name': 'Test oak', 'kind': 'tree', 'season': 'deciduous',
                                      'base': 'Oak Medium'}, 'parent-test')
        record = mixes.create({'name': 'Species mix', 'rows': [{'plant': {'species': species['id']}}]},
                              'parent-test')
        model = {'site': {'beds': [{'plants': {'mix': record['id']}}]}}
        first = lighting_fingerprint(model)
        twin_plants.update(species['id'], {'name': 'Renamed'}, 'parent-test')
        self.assertEqual(lighting_fingerprint(model), first)
        twin_plants.update(species['id'], {'season': 'evergreen'}, 'parent-test')
        second = lighting_fingerprint(model)
        self.assertNotEqual(second, first)
        self.assertEqual(mixes.get(record['id'])['revision'], record['revision'])
        (twin_plants.root() / f"{species['id']}.json").unlink()
        self.assertNotEqual(lighting_fingerprint(model), second)
        for plain in ({'site': {'beds': None}}, {'site': {'beds': []}}):
            legacy = hashlib.sha256(b'twin-lighting-1\0' + marshal.dumps(_canonical(plain, 'model'), 2)).hexdigest()[:32]
            self.assertEqual(lighting_fingerprint(plain), legacy)


if __name__ == '__main__':
    unittest.main()
