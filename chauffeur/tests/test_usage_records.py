"""Product Hub's paged usage feed. Run from chauffeur/ as a plain script."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_DATA = tempfile.TemporaryDirectory(prefix='chauffeur_records_data_', ignore_cleanup_errors=True)
os.environ['CHAUFFEUR_DATA_DIR'] = _DATA.name
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from services import auth, storage, usage_log
import main

_TOKEN = 'synthetic-usage-records-test-token-0123456789'
_TS = '2026-12-07T12:30:00-05:00'


class UsageRecordsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='chauffeur_records_')
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'usage'
        self.folder.mkdir()
        self.options = Path(self.tmp.name) / 'options.json'
        env = patch.dict(os.environ, CHAUFFEUR_USAGE_DIR=str(self.folder),
                         CHAUFFEUR_USAGE_TOKEN=_TOKEN)
        env.start()
        self.addCleanup(env.stop)
        # Never consult real add-on options, including in unset-token tests.
        options = patch.object(usage_log, '_OPTIONS_PATH', self.options)
        options.start()
        self.addCleanup(options.stop)
        storage.patch_settings({'auth_enforce': True, 'usage_log_enabled': False})
        self.client = TestClient(main.app, follow_redirects=False,
                                 headers={'cf-connecting-ip': '203.0.113.7'})
        self.addCleanup(self.client.close)

    def row(self, **fields):
        return {'ts': _TS, 'type': 'page_open', **fields}

    def write(self, month, rows):
        path = self.folder / (month + '.jsonl')
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
        return path

    def get(self, **params):
        return self.client.get('/api/usage/records', params=params,
                               headers={'authorization': 'Bearer ' + _TOKEN})

    def page(self, **params):
        response = self.get(**params)
        self.assertEqual(response.status_code, 200, response.text)
        page = response.json()
        self.assertEqual(set(page), {'records', 'next', 'more'})
        self.assertIs(type(page['more']), bool)
        self.assertRegex(page['next'], r'^[A-Za-z0-9._:-]{1,200}$')
        self.assertFalse(not page['records'] and page['more'])
        for row in page['records']:
            self.assertIn(set(row), ({'id', 'ts', 'type'}, {'id', 'ts', 'type', 'category'}))
            self.assertRegex(row['id'], r'^[A-Za-z0-9][A-Za-z0-9:._-]{0,127}$')
            self.assertRegex(row['ts'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)$')
            self.assertIn(row['type'], usage_log.TYPES)
            self.assertRegex(row['type'], r'^[a-z][a-z0-9_]{1,63}$')
            if 'category' in row:
                self.assertIsNotNone(row['category'])
                self.assertTrue(usage_log.valid_category(row['category']))
        return page

    def test_token_rejections_are_json_without_redirects(self):
        headers = (None, 'Bearer wrong-token', 'Basic ' + _TOKEN, 'Bearer',
                   'Bearer  ' + _TOKEN, 'Bearer ' + _TOKEN + ' ',
                   'Bearer ' + _TOKEN + ' extra', 'Bearer\t' + _TOKEN,
                   b'Bearer synthetic-nonascii-\xc3\xa9')
        for header in headers:
            with self.subTest(header=header):
                response = self.client.get('/api/usage/records', headers=(
                    {'authorization': header} if header else {}))
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {'detail': 'Unauthorized'})
                self.assertNotIn('location', response.headers)
        for token in (None, '', 'short', ' ' * 40):
            with self.subTest(configured=token), patch.dict(os.environ):
                if token is None:
                    os.environ.pop('CHAUFFEUR_USAGE_TOKEN', None)
                else:
                    os.environ['CHAUFFEUR_USAGE_TOKEN'] = token
                response = self.get()
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {'detail': 'Unauthorized'})
                self.assertNotIn('location', response.headers)

    def test_enforcing_guard_and_record_shape(self):
        self.assertTrue(auth.enforcing())
        self.assertEqual(auth.resolve('GET', '/api/usage/records'), auth.ANYONE)
        self.write('2026-12', [self.row(category='meals'), self.row(category=None),
                               self.row(ts='2026-12-07T12:30:00.123Z')])
        page = self.page()
        self.assertEqual(len(page['records']), 3)
        self.assertEqual(page['records'][0]['category'], 'meals')
        self.assertNotIn('category', page['records'][1])
        self.assertNotIn('category', page['records'][2])
        response = self.client.get('/api/usage/records', headers={
            'authorization': 'bEaReR ' + _TOKEN})
        self.assertEqual(response.status_code, 200)

    def test_ids_are_stable_and_unique(self):
        self.write('2026-11', [self.row()] * 3)
        self.write('2026-12', [self.row()] * 2)
        first, second = self.page(), self.page()
        ids = [r['id'] for r in first['records']]
        self.assertEqual(first, second)
        self.assertEqual(ids, ['2026-11:1', '2026-11:2', '2026-11:3',
                               '2026-12:1', '2026-12:2'])
        self.assertEqual(len(ids), len(set(ids)))

    def test_paging_2500_rows_and_empty_followup(self):
        self.write('2026-11', [self.row()] * 1250)
        self.write('2026-12', [self.row()] * 1250)
        cursor, ids, flags, sizes = 'start', [], [], []
        for _ in range(3):
            page = self.page(after=cursor, limit=1000)
            cursor = page['next']
            ids.extend(row['id'] for row in page['records'])
            flags.append(page['more'])
            sizes.append(len(page['records']))
        self.assertEqual(flags, [True, True, False])
        self.assertEqual(sizes, [1000, 1000, 500])
        expected = [f'{month}:{line}' for month in ('2026-11', '2026-12')
                    for line in range(1, 1251)]
        self.assertEqual(ids, expected)
        self.assertEqual(len(set(ids)), 2500)
        self.assertEqual(self.page(after=cursor), {'records': [], 'next': cursor, 'more': False})
        self.assertEqual(len(self.page()['records']), 1000)

    def test_append_after_final_cursor(self):
        path = self.write('2026-12', [self.row()])
        cursor = self.page()['next']
        with path.open('a', encoding='utf-8') as file:
            file.write(json.dumps(self.row(type='app_tab')) + '\n')
        page = self.page(after=cursor)
        self.assertEqual([row['id'] for row in page['records']], ['2026-12:2'])
        self.assertFalse(page['more'])

    def test_retention_deleted_cursor_month(self):
        old = self.write('2026-11', [self.row()] * 2)
        self.write('2026-12', [self.row()])
        cursor = self.page(limit=1)['next']
        old.unlink()
        page = self.page(after=cursor)
        self.assertEqual([row['id'] for row in page['records']], ['2026-12:1'])

    def test_partial_newest_waits_until_complete(self):
        path = self.write('2026-12', [self.row()])
        partial = json.dumps(self.row(type='app_tab'))
        with path.open('a', encoding='utf-8') as file:
            file.write(partial)
        page = self.page()
        self.assertEqual(page['next'], '2026-12:1')
        self.assertFalse(page['more'])
        self.assertEqual(self.page(after=page['next'])['records'], [])
        with path.open('a', encoding='utf-8') as file:
            file.write('\n')
        self.assertEqual(self.page(after=page['next'])['records'][0]['id'], '2026-12:2')

    def test_partial_old_month_consumed_with_newer_month(self):
        old = self.folder / '2026-11.jsonl'
        old.write_text('{"ts":', encoding='utf-8')
        self.write('2026-12', [])
        self.assertEqual(self.page(), {'records': [], 'next': '2026-11:1', 'more': False})
        # An older unterminated line which is valid JSON is consumable too.
        old.write_text(json.dumps(self.row()), encoding='utf-8')
        self.assertEqual(self.page()['records'][0]['id'], '2026-11:1')

    def test_invalid_lines_consumed_and_extra_fields_never_leak(self):
        rows = [None, [], self.row(type='unknown'), self.row(type=[]),
                self.row(ts='bad'), self.row(ts=None), self.row(ts=_TS + '\n'),
                self.row(category='Bad category'), self.row(category=[])]
        path = self.write('2026-12', rows)
        with path.open('ab') as file:
            file.write(b'not json\n\xff\n')
            file.write((json.dumps(self.row(category='meals', text='synthetic free text')) + '\n').encode())
            file.write(b'{"type": "unknown"}\n')
        first = self.page(limit=1)
        self.assertEqual(first['records'], [{'id': '2026-12:12', 'ts': _TS,
                                            'type': 'page_open', 'category': 'meals'}])
        self.assertTrue(first['more'], 'even an invalid consumable line means more')
        self.assertEqual(self.page(after=first['next']),
                         {'records': [], 'next': '2026-12:13', 'more': False})

    def test_empty_missing_directory_and_unconsumed_month_keep_cursor(self):
        self.assertEqual(self.page(), {'records': [], 'next': 'start', 'more': False})
        self.folder.rmdir()
        self.assertEqual(self.page(after='2026-10:9'),
                         {'records': [], 'next': '2026-10:9', 'more': False})
        self.folder.mkdir()
        self.write('2026-11', [])
        (self.folder / '2026-12.jsonl').write_text('{', encoding='utf-8')
        self.assertEqual(self.page(after='2026-10:9'),
                         {'records': [], 'next': '2026-10:9', 'more': False})

    def test_only_regular_month_files_are_read(self):
        self.write('2026-13', [self.row()])
        self.write('notes', [self.row()])
        (self.folder / '2026-10.jsonl').mkdir()
        self.assertEqual(self.page()['records'], [])
        # The file-type filter must exclude symlinks on Windows too, where
        # creating a real symlink may require privileges.
        path = self.write('2026-12', [self.row()])
        original = Path.is_symlink
        with patch.object(Path, 'is_symlink', lambda p: p == path or original(p)):
            self.assertEqual(self.page()['records'], [])

    def test_bad_parameters_are_400(self):
        for params in ({'limit': '0'}, {'limit': '1001'}, {'limit': 'abc'},
                       {'limit': '1.5'}, {'limit': ''}, {'limit': '1_0'},
                       {'limit': ' 10 '}, {'after': 'bogus'},
                       {'after': '2026-13:1'}, {'after': ''},
                       {'after': '2026-12:-1'}, {'after': '2026-12:1000000000'},
                       {'after': 'start\n'}):
            with self.subTest(params=params):
                self.assertEqual(self.get(**params).status_code, 400)

    def test_token_options_fallback_and_override(self):
        with patch.dict(os.environ):
            os.environ.pop('CHAUFFEUR_USAGE_TOKEN', None)
            self.assertIsNone(usage_log.records_token())
            for contents in ('bad json', '[]', '{}', '{"usage_records_token": 42}',
                             json.dumps({'usage_records_token': 'short'}),
                             json.dumps({'usage_records_token': ' ' * 40})):
                self.options.write_text(contents, encoding='utf-8')
                self.assertIsNone(usage_log.records_token())
            self.options.write_text(json.dumps({'usage_records_token': _TOKEN}), encoding='utf-8')
            self.assertEqual(usage_log.records_token(), _TOKEN)
            self.assertEqual(self.get().status_code, 200)
            os.environ['CHAUFFEUR_USAGE_TOKEN'] = ''
            self.assertEqual(usage_log.records_token(), _TOKEN)
            os.environ['CHAUFFEUR_USAGE_TOKEN'] = 'short'
            self.assertIsNone(usage_log.records_token(), 'nonempty env overrides options even when short')
            os.environ['CHAUFFEUR_USAGE_TOKEN'] = 'x' * 32
            self.assertEqual(usage_log.records_token(), 'x' * 32)
            os.environ['CHAUFFEUR_USAGE_TOKEN'] = '  ' + _TOKEN + '  '
            self.assertEqual(usage_log.records_token(), _TOKEN)


if __name__ == '__main__':
    unittest.main()
