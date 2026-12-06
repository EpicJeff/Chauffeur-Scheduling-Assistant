"""Local usage events and their real entry points. Run as a plain script."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

_DATA = tempfile.TemporaryDirectory(prefix='chauffeur_usage_data_', ignore_cleanup_errors=True)
os.environ['CHAUFFEUR_DATA_DIR'] = _DATA.name
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import storage, usage_log


class UsageLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='chauffeur_usage_')
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.env = patch.dict(os.environ, CHAUFFEUR_USAGE_DIR=self.tmp.name)
        self.env.start()
        self.addCleanup(self.env.stop)
        storage.patch_settings({'usage_log_enabled': True, 'auth_enforce': True})

    def rows(self):
        return [json.loads(line) for file in self.folder.glob('*.jsonl')
                for line in file.read_text(encoding='utf-8').splitlines()]

    def test_shape_and_optional_category(self):
        self.assertTrue(usage_log.log('page_open', 'meals'))
        row = self.rows()[0]
        self.assertEqual(set(row), {'ts', 'type', 'category'})
        self.assertEqual((row['type'], row['category']), ('page_open', 'meals'))
        stamp = datetime.fromisoformat(row['ts'])
        self.assertIsNotNone(stamp.utcoffset())
        self.assertEqual(stamp.microsecond, 0)
        self.assertTrue((self.folder / (stamp.strftime('%Y-%m') + '.jsonl')).is_file())
        self.assertTrue(usage_log.log('app_tab'))
        self.assertEqual(set(self.rows()[1]), {'ts', 'type'})

    def test_invalid_input_writes_nothing(self):
        for category in ('two words', 'Meals', 'a' * 33, '', '-meals', 'meals\n', [], 12):
            self.assertFalse(usage_log.log('page_open', category))
        for event_type in ('unknown', [], None):
            self.assertFalse(usage_log.log(event_type, 'meals'))
        self.assertEqual(self.rows(), [])

    def test_retention_only_on_new_month(self):
        now = datetime.now().astimezone()
        month = now.year * 12 + now.month - 1
        def filename(age):
            year, zero_month = divmod(month - age, 12)
            return self.folder / f'{year:04d}-{zero_month + 1:02d}.jsonl'
        old, recent, boundary = filename(14), filename(2), filename(13)
        unrelated = self.folder / 'notes.jsonl'
        invalid = self.folder / '2000-99.jsonl'
        nested = self.folder / 'nested'
        nested.mkdir()
        nested_old = nested / old.name
        for file in (old, recent, boundary, unrelated, invalid, nested_old):
            file.write_text('', encoding='utf-8')
        self.assertTrue(usage_log.log('page_open'))
        self.assertFalse(old.exists())
        self.assertTrue(all(p.exists() for p in (recent, boundary, unrelated, invalid, nested_old)))
        old.write_text('', encoding='utf-8')
        self.assertTrue(usage_log.log('page_open'))
        self.assertTrue(old.exists(), 'retention only runs when opening a new month')

    def test_directory_precedence(self):
        self.assertEqual(Path(usage_log.usage_dir()), self.folder)
        with patch.dict(os.environ):
            os.environ.pop('CHAUFFEUR_USAGE_DIR')
            with patch('services.usage_log.os.path.exists', return_value=True):
                self.assertEqual(Path(usage_log.usage_dir()), Path('/share/chauffeur_usage'))
            with patch('services.usage_log.os.path.exists', return_value=False):
                self.assertEqual(Path(usage_log.usage_dir()), Path(storage.DB_PATH).parent / 'usage')

    def test_off_after_cached_write_and_back_on(self):
        self.assertTrue(usage_log.log('app_tab'))
        storage.patch_settings({'usage_log_enabled': False})
        self.assertFalse(usage_log.log('app_tab'))
        self.assertEqual(len(self.rows()), 1)
        storage.update_settings({**storage.get_settings(), 'usage_log_enabled': True})
        self.assertTrue(usage_log.log('app_tab'))

    def test_unwritable_and_settings_failure_never_raise(self):
        with patch('services.usage_log.Path.mkdir', side_effect=PermissionError):
            self.assertFalse(usage_log.log('app_tab'))
        usage_log.invalidate_settings()
        with patch.object(storage, 'get_settings', side_effect=RuntimeError):
            self.assertFalse(usage_log.log('app_tab'))
        self.assertEqual(self.rows(), [])

    def test_concurrent_lines_are_complete(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertTrue(all(pool.map(lambda _: usage_log.log('app_tab', 'myday'), range(40))))
        self.assertEqual(len(self.rows()), 40)

    def client(self):
        from fastapi.testclient import TestClient
        import main
        # Ingress-shaped forwarded headers avoid the local SERVICE grace.
        return TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test',
                                           'x-forwarded-for': '192.0.2.10',
                                           'x-member-token': 'synthetic-member-token'})

    def test_beacon_validation_and_auth(self):
        from services import auth
        self.assertEqual(auth.resolve('POST', '/api/usage'), auth.WALL)
        with patch.object(storage, 'get_member_by_token', return_value={'id': 'test', 'role': 'parent'}):
            client = self.client()
            self.assertEqual(client.post('/api/usage', json={'type': 'app_tab', 'category': 'myday'}).status_code, 204)
            self.assertEqual(self.rows()[0]['category'], 'myday')
            for payload in ({'type': 'page_open'}, {'type': 'unknown'},
                            {'type': 'app_tab', 'category': 'Bad category'},
                            {'type': 'app_tab', 'category': 123}, [], {}):
                self.assertEqual(client.post('/api/usage', json=payload).status_code, 400)
            storage.patch_settings({'usage_log_enabled': False})
            self.assertEqual(client.post('/api/usage', json={'type': 'app_tab'}).status_code, 204)
            self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.client().post('/api/usage', json={'type': 'app_tab'}).status_code, 401)

    def test_pages_and_editor_entry_points(self):
        from services import twin_store
        with patch.object(storage, 'get_member_by_token', return_value={'id': 'test', 'role': 'parent'}):
            client = self.client()
            self.assertEqual(client.get('/meals').status_code, 200)
            self.assertEqual(client.get('/meals?panel=true').status_code, 200)
            self.assertEqual(client.get('/health').status_code, 200)
            self.assertEqual(client.get('/api/settings/index').status_code, 200)
            self.assertEqual(client.get('/not-a-page').status_code, 404)
            self.assertEqual([(r['type'], r['category']) for r in self.rows()],
                             [('page_open', 'meals'), ('panel_open', 'meals')])
            with patch.object(twin_store, 'save_hand_edit', return_value=1) as save:
                self.assertEqual(client.put('/api/house/twin/plan', json={'plan': {}}).status_code, 200)
                save.assert_called_once()
            self.assertEqual(self.rows()[-1]['type'], 'editor_save')
            self.assertEqual(self.rows()[-1]['category'], 'house')
            with patch.object(twin_store, 'save_hand_edit', side_effect=ValueError('invalid plan')):
                self.assertEqual(client.put('/api/house/twin/plan', json={}).status_code, 400)
            self.assertEqual(len(self.rows()), 3)
            client.get('/board/synthetic-personal-title?panel=true')
            self.assertEqual(self.rows()[-1]['category'], 'board')

    def test_agent_channels_and_proposal_exclusion(self):
        from services import agent_router
        from services.voice_identity import VoiceContext
        voice = VoiceContext('test', 'test', 'test', 'test')
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'message': 'Done.', 'tool_calls': []}) as model:
            for source, at_panel, category in [('voice', False, 'voice'), ('admin', True, 'panel'),
                                              ('family', False, 'dm'), ('pwa', False, 'chat'),
                                              ('admin', False, 'chat'), ('unknown', False, 'other')]:
                agent_router.process_agent_request('test', source=source, at_panel=at_panel, voice_context=voice)
                self.assertEqual(self.rows()[-1]['category'], category)
            self.assertEqual(model.call_count, 6)
            agent_router.process_agent_request('test', propose_only=True)
        self.assertEqual(len(self.rows()), 6)
        self.assertTrue(all(row['type'] == 'argyle_request' for row in self.rows()))

    def test_privacy_toggle_route_and_save(self):
        import main
        with patch.object(storage, 'get_member_by_token', return_value={'id': 'test', 'role': 'parent'}), \
                patch.object(main, 'trigger_background_refresh'):
            client = self.client()
            page = client.get('/settings')
            self.assertEqual(page.status_code, 200)
            self.assertIn('x-model="usage_log_enabled"', page.text)
            self.assertEqual(client.post('/api/settings', json={'usage_log_enabled': False}).status_code, 200)
            self.assertFalse(storage.get_settings()['usage_log_enabled'])
            self.assertFalse(usage_log.log('app_tab'))
            self.assertEqual(client.post('/api/settings', json={'usage_log_enabled': True}).status_code, 200)
            self.assertTrue(usage_log.log('app_tab'))

    def test_phone_beacon_and_toggle_javascript(self):
        from twin_editor_dom import run_node
        root = Path(__file__).resolve().parents[1]
        app = (root / 'templates/app.html').read_text(encoding='utf-8')
        switch = app[app.index('        function setView('):app.index('        let musicWidgetStarted')]
        settings = (root / 'templates/settings.html').read_text(encoding='utf-8')
        index = settings[settings.index('        function settingsIndex()'):settings.index('    </script>', settings.index('        function settingsIndex()'))]
        driver = r'''
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const input = JSON.parse(readFileSync(process.argv[2]));
const window = {location: {pathname: '/ingress/test/settings'}};
const localStorage = {setItem() {}};
let currentView = 'myday', pwaHouseActive = false, musicWidgetStarted = false;
const apiBase = '';
const currentMemberRole = () => 'parent', pwaChildStage = () => null;
const updateTabBar = () => {}, applyViewVisibility = () => {};
let requests = [];
let fetch = (url, options) => { requests.push([url, options]); return Promise.reject(Error('offline')); };
eval(input.switch + `
setView('more'); setView('more'); setView('more', 'focus');
assert.equal(requests.length, 1);
assert.equal(requests[0][0], 'api/usage');
assert.deepEqual(JSON.parse(requests[0][1].body), {type:'app_tab', category:'more'});
fetch = () => {throw Error('offline')}; setView('music');
assert.equal(currentView, 'music');
`);
await Promise.resolve();
let enabled = true;
fetch = async (url, options) => {
  if (options) { enabled = JSON.parse(options.body).usage_log_enabled; return {ok: true}; }
  return {ok: true, json: async () => ({groups: [{settings: [{key: 'usage_log_enabled', value: enabled}]}]})};
};
const ui = eval(input.index + '; settingsIndex()');
await ui.load(); assert.equal(ui.privacyLoaded, true); assert.equal(ui.usage_log_enabled, true);
ui.usage_log_enabled = false; await ui.saveUsage();
assert.equal(enabled, false); assert.equal(ui.privacyStatus, 'Saved'); assert.equal(ui.privacySaving, false);
fetch = async () => {throw Error('offline')};
ui.usage_log_enabled = true; await ui.saveUsage();
assert.equal(ui.usage_log_enabled, false); assert.match(ui.privacyStatus, /Could not save/);
console.log('phone view changes and privacy save handlers ran');
'''
        code, output = run_node(driver, {'switch': switch, 'index': index})
        self.assertEqual(code, 0, output)


if __name__ == '__main__':
    unittest.main(verbosity=2)
