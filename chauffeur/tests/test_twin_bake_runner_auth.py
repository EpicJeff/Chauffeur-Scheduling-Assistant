"""Scoped runner credentials and bake queue endpoints, through the real app."""
import hashlib
import hmac
import logging
from pathlib import Path
import subprocess
import threading
import traceback
from unittest.mock import patch

from test_twin_publish import seed, moved, ts, KEY
from test_twin_ha_routes import Ctx
from services import auth, storage

QUEUE = '/api/house/bake-queue'
TOKEN = '/api/account/runner-token'


def mint(c):
    response = c.client.post(TOKEN, headers=c.mum)
    assert response.status_code == 200, response.text
    return response.json()['runner_token']


def test_token_lifecycle():
    seed()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        storage.patch_settings({'bake_runner_token_hash': None, 'queue_test_keep': 'kept'})
        assert c.client.get(TOKEN, headers=c.mum).json() == {'set': False}
        token = mint(c)
        assert storage.get_settings()['bake_runner_token_hash'] == hashlib.sha256(token.encode()).hexdigest()
        assert token not in str(storage.get_settings())
        assert storage.get_settings()['queue_test_keep'] == 'kept'
        assert c.client.get(TOKEN, headers=c.mum).json() == {'set': True}
        headers = {'X-Runner-Token': token}
        assert c.client.get(QUEUE, headers=headers).status_code == 200
        mint(c)
        assert c.client.get(QUEUE, headers=headers).status_code == 401
        headers = {'X-Runner-Token': mint(c)}
        assert c.client.delete(TOKEN, headers=c.mum).status_code == 200
        assert 'bake_runner_token_hash' not in storage.get_settings()
        assert c.client.get(QUEUE, headers=headers).status_code == 401


def test_runner_scope_including_audit_and_page_query():
    seed()
    with Ctx() as c, patch('services.twin_site.start_bearing_job'):
        token = mint(c)
        headers = {'X-Runner-Token': token}
        assert c.client.get('/api/house/twin?draft=1', headers=headers).status_code == 200
        assert not auth.identify({}, {'runner_token': token}).get('runner')
        assert auth.identify({}, {'runner_token': token}, method='GET',
                             path_template='/house/twin/bake-runner').get('runner') is True
        assert auth.resolve('GET', '/house/twin/bake-runner') == auth.PARENTS
        assert auth.check_request('GET', '/house/twin/bake-runner', {}, {'runner_token': token}) is None
        for path in ('/api/house/twin/publish', '/api/house/twin/draft/reset', QUEUE,
                     QUEUE + '/jobs/fake/cancel', TOKEN, '/api/settings'):
            for enforcing in (True, False):
                c.extra['auth_enforce'] = enforcing
                result = c.client.post(path, headers=headers, json={})
                assert result.status_code == 403, (path, enforcing, result.text)
        for method in ('get', 'delete'):
            assert getattr(c.client, method)(TOKEN, headers=headers).status_code == 403
        assert auth.check_request('GET', '/unclassified', {'x-runner-token': token}, {})['status'] == 403
        expected = {
            ('GET', '/house/twin/bake-runner'),
            ('GET', '/api/house/bake-queue'),
            ('POST', '/api/house/bake-queue/claim'),
            ('GET', '/api/house/bake-queue/jobs/{job_id}/house'),
            ('POST', '/api/house/bake-queue/jobs/{job_id}/progress'),
            ('POST', '/api/house/bake-queue/jobs/{job_id}/finish'),
            ('GET', '/api/house/twin'),
            ('GET', '/api/house/twin/revision'),
            ('GET', '/api/house/twin/rounds/{round_id}'),
            ('GET', '/api/house/twin/kit/{kit_id}'),
            ('GET', '/api/house/twin/stage'),
            ('GET', '/api/house/twin/neighbourhood'),
            ('GET', '/api/house/twin/light-looks'),
            ('GET', '/api/house/twin/materials/manifest'),
            ('GET', '/api/house/twin/materials/{id}/{file:path}'),
            ('GET', '/api/house/twin/imports'),
            ('GET', '/api/house/twin/imports/{asset_id}/{name:path}'),
            ('GET', '/api/house/twin/library/{asset_id}/{name:path}'),
            ('GET', '/api/house/twin/plants'),
            ('GET', '/api/house/models'),
            ('GET', '/api/house/models/{asset_id}'),
            ('GET', '/api/house/facades'),
            ('GET', '/api/house/neighborhood'),
            ('GET', '/api/house/atlases/{key}'),
            ('PUT', '/api/house/atlases/{key}'),
            ('GET', '/api/house/bakes'),
            ('GET', '/api/house/bakes/{key}'),
            ('GET', '/api/house/bakes/{key}/{page}.png'),
            ('GET', '/api/house/bakes/{key}/grid/{name}.bin'),
            ('POST', '/api/house/bakes/{key}/lease'),
            ('POST', '/api/house/bakes/{key}/{page}.png'),
            ('POST', '/api/house/bakes/{key}/grid/{name}.bin'),
            ('PUT', '/api/house/bakes/{key}'),
        }
        assert expected == auth.RUNNER_ROUTES
        assert all(auth.resolve(m, p) is not None for m, p in expected)
        for path in ('/api/house/camera/camera.test', '/api/house/ha/link', '/api/house/live',
                     '/api/house/editor/houses/fake/download', '/api/house/models/sources/fake',
                     '/api/house/twin/neighbourhood/style'):
            for enforcing in (True, False):
                c.extra['auth_enforce'] = enforcing
                response = c.client.get(path, headers=headers)
                assert response.status_code == 403, (path, enforcing, response.text)
        # StaticFiles is a public mount, independent of the page's query token.
        assert c.client.get('/static/twin/bake/bake_clock.js').status_code == 200


def test_http_queue_and_bake_uploads():
    seed()
    with Ctx() as c, patch('services.twin_site.start_bearing_job'):
        token = mint(c)
        headers = {'X-Runner-Token': token, 'X-Bake-Owner': 'pc-test'}
        assert c.client.post(QUEUE + '/claim', headers=c.mum, json={'runner': 'pc-test'}).status_code == 403
        for force in (None, 'true', 1):
            assert c.client.post(QUEUE, headers=c.mum,
                                 json={'round': ts.current_id(), 'key': KEY, 'force': force}).status_code == 400
        response = c.client.post(QUEUE, headers=c.mum, json={'round': ts.current_id(), 'key': KEY, 'publish': True, 'force': True})
        assert response.status_code == 200, response.text
        job = response.json()
        assert job['force'] is True
        assert job['asked_by'] == 'mum'
        original_plan = ts.current()
        base = QUEUE + '/jobs/' + job['id']
        original_live = c.client.get('/api/house/live?draft=1', headers=c.mum).json()
        moved()
        house = c.client.get(base + '/house', headers=headers)
        assert house.status_code == 200, house.text
        house = house.json()
        assert house['round'] == job['round'] != ts.current_id()
        assert house['plan'] == original_plan
        assert house['lighting'] == ts.round_lighting(job['round'])
        assert house['revision']['round'] == job['round']
        assert house['job']['force'] is True
        assert c.client.get(base + '/house', headers=c.mum).json()['live'] == original_live
        assert house['live']['rooms'] == original_live['rooms']
        draft_live = c.client.get('/api/house/live?draft=1', headers=c.mum).json()
        assert house['live']['rooms'] != draft_live['rooms']
        assert all(k in house for k in ('plan', 'round', 'lighting', 'kit_id', 'site', 'stage', 'revision', 'job'))
        for runner in ('', 'has space', 'x' * 65, None, 10):
            assert c.client.post(QUEUE + '/claim', headers=headers, json={'runner': runner}).status_code == 400
        result = c.client.post(QUEUE + '/claim', headers=headers, json={'runner': 'pc-test'})
        assert result.status_code == 200 and result.json()['job']['id'] == job['id'], result.text
        assert result.json()['job']['force'] is True
        assert c.client.post(base + '/progress', headers=headers,
                             json={'runner': 'other', 'done': 0, 'total': 1, 'phase': 'bake'}).status_code == 409
        result = c.client.post(base + '/progress', headers=headers,
                               json={'runner': 'pc-test', 'done': 1, 'total': 1, 'phase': 'bake'})
        assert result.json() == {'cancel': False}, result.text
        lease = c.client.post('/api/house/bakes/' + KEY + '/lease', headers=headers, json={'owner': 'pc-test'})
        assert lease.status_code == 200, lease.text
        # The bake service validates real PNG bytes; reuse its tiny valid fixture.
        from test_twin_bakes import png
        page = c.client.post('/api/house/bakes/' + KEY + '/0.png', headers=headers, content=png())
        assert page.status_code == 200, page.text
        manifest = c.client.put('/api/house/bakes/' + KEY, headers=headers,
                                json={'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True})
        assert manifest.status_code == 200, manifest.text
        result = c.client.post(base + '/finish', headers=headers, json={'runner': 'pc-test', 'ok': True})
        assert result.status_code == 200, result.text
        assert result.json()['state'] == 'done' and result.json()['publish_result'] == 'skipped-draft-changed'
        assert c.client.get(QUEUE + '/jobs/missing/house', headers=headers).status_code == 404


def test_query_token_scope_and_identity_precedence():
    seed()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        token = mint(c)
        query = {'runner_token': token}
        page = c.client.get('/house/twin/bake-runner', params=query)
        assert page.status_code == 200, page.text
        assert 'runner-status' in page.text and 'runner-scene' in page.text
        assert token not in page.text
        assert 'HttpOnly' in page.headers['set-cookie']
        assert 'path=' not in page.headers['set-cookie'].lower()
        stored_hash = hashlib.sha256(token.encode()).hexdigest()
        derived = hmac.new(stored_hash.encode(), b'bake-runner-page', 'sha256').hexdigest()
        assert 'chf_bake_runner=' + derived in page.headers['set-cookie']
        assert token not in page.headers['set-cookie']
        assert c.client.get(QUEUE, headers={'X-Runner-Token': derived}).status_code == 401
        assert not auth.identify({'cookie': 'chf_bake_runner=' + token}, {}, method='GET',
                                 path_template='/house/twin/bake-runner').get('runner')
        assert c.client.get('/house/twin/bake-runner').status_code == 200
        # Cookie is a page-navigation credential only, never an API credential.
        assert not auth.identify({'cookie': 'chf_bake_runner=' + token}, {}).get('runner')
        assert auth.check_request('GET', '/api/house/bake-queue', {'cookie': 'chf_bake_runner=' + token}, {})['status'] == 401
        c.client.cookies.clear()
        assert c.client.get('/house/twin/bake-runner').status_code == 401
        assert c.client.get('/api/house/twin', params=query).status_code == 401
        assert auth.check_request('GET', '/house/twin/bake-runner', {}, query) is None
        assert not auth.identify({}, query, method='POST', path_template='/house/twin/bake-runner').get('runner')
        for other in (c.panel, c.mum):
            headers = {k.lower(): v for k, v in other.items()}
            headers['x-runner-token'] = token
            assert auth.identify(headers, {}) == {'tier': auth.PARENT, 'member': None, 'runner': True}
            # Also exercise the real guard with the combined credentials.
            response = c.client.get('/api/house/live', headers=headers)
            assert response.status_code == 403, response.text


def test_runner_reload_cookie_revokes_with_token_and_cannot_read_other_pages():
    seed()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        token = mint(c)
        page = c.client.get('/house/twin/bake-runner', params={'runner_token': token})
        assert page.status_code == 200
        cookie = {'cookie': 'bad cookie; chf_bake_runner=' + auth.runner_page_cookie(hashlib.sha256(token.encode()).hexdigest())}
        assert auth.identify(cookie, {}, method='GET', path_template='/house/twin/bake-runner').get('runner') is True
        assert not auth.identify(cookie, {}, method='GET', path_template='/config').get('runner')
        assert c.client.get('/house/twin/bake-runner').status_code == 200
        mint(c)
        assert c.client.get('/house/twin/bake-runner').status_code == 401


def test_runner_page_survives_settings_revocation_or_read_failure():
    seed()
    with Ctx() as c:
        token = mint(c)
        who = auth.identify({'x-runner-token': token}, {}, method='GET',
                            path_template='/house/twin/bake-runner')
        assert who.get('runner') is True
        for settings in ({}, None, {'bake_runner_token_hash': None}, RuntimeError('read failed')):
            with patch.object(auth, 'identify', return_value=who), patch.object(storage, 'get_settings') as read:
                if isinstance(settings, Exception):
                    read.side_effect = settings
                else:
                    read.return_value = settings
                page = c.client.get('/house/twin/bake-runner', params={'runner_token': token})
            assert page.status_code == 200, page.text
            assert 'chf_bake_runner' not in page.headers.get('set-cookie', '')


def test_runner_accepts_valid_cookie_after_stale_raw_cookie():
    seed()
    with Ctx() as c:
        token = mint(c)
        derived = auth.runner_page_cookie(hashlib.sha256(token.encode()).hexdigest())
        cookies = f'chf_bake_runner={token}; chf_bake_runner={derived}'
        assert auth.identify({'cookie': cookies}, {}, method='GET',
                             path_template='/house/twin/bake-runner').get('runner') is True
        assert c.client.get('/house/twin/bake-runner', headers={'cookie': cookies}).status_code == 200
        assert not auth.identify({'cookie': cookies}, {}, method='GET',
                                 path_template=QUEUE).get('runner')


def test_runner_cookie_secure_and_access_log_redaction():
    import main
    from starlette.requests import Request
    seed()
    with Ctx() as c:
        token = mint(c)
        for scheme, forwarded, secure in [('http', '', False), ('https', '', True), ('http', 'https', True),
                                           ('http', 'https, http', True), ('http', ' HTTPS , http', True),
                                           ('http', 'http, https', False)]:
            request = Request({'type': 'http', 'method': 'GET', 'path': '/house/twin/bake-runner',
                               'scheme': scheme, 'server': ('testserver', 80),
                               'query_string': ('runner_token=' + token).encode(),
                               'headers': [(b'x-forwarded-proto', forwarded.encode())]})
            cookie = main.house_twin_bake_runner_page(request).headers['set-cookie']
            assert ('; Secure' in cookie) is secure, cookie
            assert 'path=' not in cookie.lower()
        for message, args in [('GET /house/twin/bake-runner?runner_token=synthetic&runner=pc', ()),
                              ('%s', ('GET /house/twin/bake-runner?runner_token=synthetic&runner=pc',))]:
            record = logging.LogRecord('test', logging.INFO, '', 1, message, args, None)
            main._AccessLogTokens().filter(record)
            assert 'runner_token=-&runner=pc' in record.getMessage()
            assert 'synthetic' not in record.getMessage()


def test_job_live_keeps_round_fixtures_after_draft_edit_without_ha_too():
    for available in (True, False):
        seed()
        entity = 'light.kitchen_ceiling'
        fixture = {'id': 'fixture:00000000-0000-4000-8000-000000000001',
                   'shape': 'point', 'ref': 'absolute', 'at': [10, 10, 1]}
        def setup(model):
            model['light_fixtures'] = {entity: [fixture]}
            # Old rounds may still contain a display name instead of an HA area id.
            model['buildings'][0]['rooms'][0]['ha_area'] = 'Kitchen'
            return model
        ts.update_model(setup)
        with Ctx(available=available) as c:
            headers = {'X-Runner-Token': mint(c)}
            response = c.client.post(QUEUE, headers=c.mum,
                                     json={'round': ts.current_id(), 'key': KEY})
            assert response.status_code == 200, response.text
            base = QUEUE + '/jobs/' + response.json()['id'] + '/house'
            before = c.client.get('/api/house/live?draft=1', headers=c.mum).json()
            changed = {**fixture, 'at': [20, 20, 3]}
            ts.update_model(lambda model: {**model, 'light_fixtures': {entity: [changed]}})
            response = c.client.get(base, headers=headers)
            assert response.status_code == 200, response.text
            live = response.json()['live']
            draft = c.client.get('/api/house/live?draft=1', headers=c.mum).json()
            for key in ('light_fixtures', 'light_fixtures_meta', 'light_fixtures_signatures'):
                assert live[key] == before[key], key
            assert live['rooms'] == before['rooms']
            assert live['light_fixtures'][entity][0]['at'] == [10, 10, 1]
            assert live['light_fixtures_signatures'] != draft['light_fixtures_signatures']
            assert live['available'] is available


def test_job_house_releases_store_locks_before_ha_calls():
    from services import twin_ha

    seed()
    with Ctx() as c:
        headers = {'X-Runner-Token': mint(c)}
        response = c.client.post(QUEUE, headers=c.mum,
                                 json={'round': ts.current_id(), 'key': KEY})
        assert response.status_code == 200, response.text
        catalogue = twin_ha.safe_catalogue
        lock_checks = []

        def checked_catalogue():
            acquired = []

            def probe():
                for lock in (ts.LIFECYCLE, ts._LOCK):
                    held = lock.acquire(blocking=False)
                    acquired.append(held)
                    if held:
                        lock.release()

            thread = threading.Thread(target=probe, daemon=True)
            thread.start()
            thread.join(timeout=5)
            assert not thread.is_alive(), 'store lock probe did not finish'
            lock_checks.append(acquired)
            return catalogue()

        with patch.object(twin_ha, 'safe_catalogue', side_effect=checked_catalogue) as call:
            house = c.client.get(QUEUE + '/jobs/' + response.json()['id'] + '/house', headers=headers)
        assert house.status_code == 200, house.text
        call.assert_called_once()
        assert lock_checks == [[True, True]], 'HA catalogue read held the lifecycle or store lock'
        assert house.json()['live']['available'] is True


def test_settings_hide_and_protect_runner_hash():
    seed()
    with Ctx() as c:
        token = mint(c)
        expected = hashlib.sha256(token.encode()).hexdigest()
        response = c.client.get('/api/settings', headers=c.mum)
        assert response.status_code == 200, response.text
        assert 'bake_runner_token_hash' not in response.json()
        assert response.json()['bake_runner_token_set'] is True
        for incoming in ('forged-hash', ''):
            response = c.client.post('/api/settings', headers=c.mum,
                                     json={'bake_runner_token_hash': incoming})
            assert response.status_code == 200, response.text
            assert storage.get_settings()['bake_runner_token_hash'] == expected
        assert c.client.delete(TOKEN, headers=c.mum).status_code == 200
        assert c.client.get('/api/settings', headers=c.mum).json()['bake_runner_token_set'] is False


def test_config_token_controls_execute():
    source = Path('templates/config.html').read_text(encoding='utf-8')
    methods = source[source.index('async loadRunnerTokenStatus()'):source.index("// Argyle's credential (auth arc S7)")]
    script = r'''
const assert = require('node:assert/strict');
let consent = true, fail = false, copied, calls = [];
global.promptConfirm = async () => consent;
global.showGlobalAlert = () => {};
Object.defineProperty(globalThis, 'navigator', {value: {clipboard: {writeText: async t => {copied = t;}}}, configurable: true});
global.fetch = async (path, options = {}) => {
  calls.push([path, options.method || 'GET']);
  return {ok: !fail, json: async () => ({set: true, runner_token: 'synthetic-test-token', detail: 'test error'})};
};
const app = {runnerToken: '', runnerTokenSet: false, runnerBusy: false, METHODS};
(async () => {
  await app.loadRunnerTokenStatus(); assert.equal(app.runnerTokenSet, true);
  await app.rotateRunnerToken(); assert.equal(app.runnerToken, 'synthetic-test-token'); assert.equal(app.runnerBusy, false);
  await app.copyRunnerToken(); assert.equal(copied, app.runnerToken);
  consent = false; const count = calls.length;
  await app.rotateRunnerToken(); await app.revokeRunnerToken(); assert.equal(calls.length, count);
  consent = true; fail = true; await app.revokeRunnerToken(); assert.equal(app.runnerTokenSet, true); assert.equal(app.runnerBusy, false);
  fail = false; await app.revokeRunnerToken(); assert.equal(app.runnerTokenSet, false); assert.equal(app.runnerToken, '');
  assert.equal(calls.at(-1)[1], 'DELETE');
})().catch(e => {console.error(e); process.exitCode = 1;});
'''.replace('METHODS', methods)
    result = subprocess.run(['node', '-'], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    with Ctx() as c:
        response = c.client.get('/config', headers=c.mum)
        assert response.status_code == 200 and 'id="bake-runner"' in response.text


def run():
    tests = [fn for name, fn in globals().items() if name.startswith('test_')]
    failed = 0
    for fn in tests:
        try:
            fn()
            print('PASS', fn.__name__)
        except Exception:
            failed += 1
            traceback.print_exc()
    print(f'{len(tests) - failed}/{len(tests)} passed')
    return bool(failed)


if __name__ == '__main__':
    raise SystemExit(run())
