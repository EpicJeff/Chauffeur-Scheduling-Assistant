"""Scoped runner credentials and bake queue endpoints, through the real app."""
import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import traceback
from unittest.mock import patch

from test_twin_publish import seed, moved, ts, KEY
from test_twin_ha_routes import Ctx
from services import auth, storage, runner_launch

QUEUE = '/api/house/bake-queue'
TOKEN = '/api/account/runner-token'


def mint(c):
    response = c.client.post(TOKEN, headers=c.mum)
    assert response.status_code == 200, response.text
    return response.json()['runner_token']


def test_panel_tests_runner_read_only_with_cookie_and_header():
    from services import twin_panel_tests
    path = '/api/house/panel-tests'
    with Ctx() as c, patch.object(twin_panel_tests, 'runs', return_value=[]):
        c.extra['service_local_grace'] = False
        headers = {'X-Runner-Token': mint(c)}
        assert c.client.get(path, headers=headers).status_code == 200
        assert c.client.post(path, headers=headers, json={}).status_code == 403
        assert c.client.get('/house/twin/bake-runner', headers=headers).status_code == 200
        assert c.client.get(path).status_code == 200, 'runner page cookie may collect measurements'
        assert c.client.post(path, json={}).status_code == 401, 'out-of-scope cookie is not an identity'


def current_runner(name):
    import main
    return {'runner': name, 'version': main._bake_runner_version()}


def test_runner_page_version_is_lazy_and_tracks_module_stats():
    import main
    with tempfile.TemporaryDirectory() as tmp, patch.object(main, 'BASE_DIR', tmp):
        static = Path(tmp) / 'static'
        module = static / 'twin' / 'sample.js'
        module.parent.mkdir(parents=True)
        module.write_text('sample', encoding='utf-8')
        os.utime(module, (1000, 1000))
        with patch.object(main, 'STATIC_DIR', static):
            with patch.object(main, '_BAKE_RUNNER_VERSION', None):
                first = main._bake_runner_version()
                os.utime(module, (2000, 2000))
                assert main._bake_runner_version() == first
            with patch.object(main, '_BAKE_RUNNER_VERSION', None):
                assert main._bake_runner_version() != first
            with patch.object(main, '_BAKE_RUNNER_VERSION', None):
                before_cook = main._bake_runner_version()
            cooked = static / 'twin' / 'cooked' / 'cook_job.js'
            cooked.parent.mkdir()
            cooked.write_text('new cooked module', encoding='utf-8')
            with patch.object(main, '_BAKE_RUNNER_VERSION', None):
                assert main._bake_runner_version() != before_cook


def test_runner_page_version_tracks_sorted_object_schema():
    import main
    from services import twin_objects

    def version_for(schema):
        with patch.object(twin_objects, 'SCHEMA', schema), patch.object(main, '_BAKE_RUNNER_VERSION', None):
            return main._bake_runner_version()

    first = version_for({'z': {'b': 2, 'a': 1}, 'a': True})
    assert first == version_for({'a': True, 'z': {'a': 1, 'b': 2}})
    assert first != version_for({'a': True, 'z': {'a': 1, 'b': 3}})


def test_runner_page_version_tracks_baker_scripts():
    import main
    from services import twin_bake_queue

    def version_for(digest):
        with patch.object(twin_bake_queue, 'baker_scripts', return_value=digest), \
                patch.object(main, '_BAKE_RUNNER_VERSION', None):
            return main._bake_runner_version()

    assert version_for('a' * 64) != version_for('b' * 64)


def test_claim_version_gates_queue_and_legacy_runner():
    import main
    from services import twin_bake_queue as queue

    seed()
    with Ctx() as c, patch.dict(queue._RUNNER, name=None, last_seen=None):
        c.extra['service_local_grace'] = False
        headers = {'X-Runner-Token': mint(c)}
        bad = {'X-Runner-Token': 'bad-token'}
        page = c.client.get('/house/twin/bake-runner', headers=c.mum)
        assert page.status_code == 200, page.text
        rendered = re.search(r'window\.chfRunnerVersion = "([a-f0-9]+)";', page.text)
        assert rendered, 'The runner page is missing its version'
        version = rendered.group(1)
        assert version == main._bake_runner_version()
        legacy = {'runner': 'pc-legacy'}
        matching = {'runner': 'pc-current', 'version': version}
        outdated = {'runner': 'pc-outdated', 'version': 'outdated'}

        def claim(body, actor=headers, status=200):
            response = c.client.post(QUEUE + '/claim', headers=actor, json=body)
            assert response.status_code == status, response.text
            return response.json()

        assert 'job' not in claim(legacy, bad, 401)
        assert queue.status()['runner']['last_seen'] is None
        assert claim(legacy) == {'job': None}
        job = queue.enqueue(ts.current_id(), KEY, True, None, force=True)
        for body in (legacy, matching, outdated):
            claim(body, bad, 401)
        assert queue.get(job['id']) == job
        with patch.object(queue, '_now', return_value=900):
            assert claim(outdated) == {'job': None, 'reload': True}
            assert queue.get(job['id']) == job
            assert queue.status()['runner'] == {'name': 'pc-outdated', 'last_seen': 900, 'baker': None, 'connected': True}
            assert claim({**legacy, 'version': None}) == {'job': None, 'reload': True}
            assert claim(legacy) == {'job': {'id': 'runner-update', 'round': 0, 'key': '', 'force': False,
                                             'kind': 'lightmap'}}
            assert queue.get(job['id']) == job
            state = c.client.get(QUEUE, headers=c.mum).json()
            assert state['active']['id'] == job['id'] and state['recent'] == []
            assert state['runner'] == {'name': 'pc-legacy', 'last_seen': 900, 'baker': None, 'connected': True}

        stand_in = QUEUE + '/jobs/runner-update'
        for method, suffix in [('GET', 'house'), ('POST', 'progress'),
                               ('POST', 'begin-commit'), ('POST', 'finish')]:
            kwargs = {'json': legacy} if method == 'POST' else {}
            path = f'{stand_in}/{suffix}'
            assert c.client.request(method, path, headers=headers, **kwargs).status_code == 409
            assert c.client.request(method, path, headers=bad, **kwargs).status_code == 401

        with patch.object(queue, '_now', return_value=1000):
            real = claim(matching)['job']
            assert (real['id'], real['state'], real['force'], real['publish']) == (job['id'], 'running', True, True)
            successor = queue.enqueue(ts.current_id(), 'b' * len(KEY), False, None)
            assert claim(legacy) == {'job': None}
            assert queue.get(successor['id']) == successor
        with patch.object(queue, '_now', return_value=1121):
            assert claim(outdated) == {'job': None, 'reload': True}
            assert queue.get(job['id'])['state'] == 'cancelled'
            assert queue.get(successor['id']) == successor
            assert claim(matching)['job']['id'] == successor['id']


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
        assert not auth.identify({}, {'runner_token': token}, method='GET',
                                 path_template='/house/twin/bake-runner').get('runner')
        assert auth.resolve('GET', '/house/twin/bake-runner') == auth.PARENTS
        assert auth.check_request('GET', '/house/twin/bake-runner', {}, {'runner_token': token})['status'] == 401
        for path in ('/api/house/twin/publish', '/api/house/twin/draft/reset', QUEUE,
                     QUEUE + '/jobs/fake/cancel', TOKEN, '/api/settings'):
            for enforcing in (True, False):
                c.extra['auth_enforce'] = enforcing
                result = c.client.post(path, headers=headers, json={})
                assert result.status_code == 403, (path, enforcing, result.text)
        for method in ('get', 'delete'):
            assert getattr(c.client, method)(TOKEN, headers=headers).status_code == 403
        assert auth.check_request('GET', '/unclassified', {'x-runner-token': token}, {})['status'] == 403
        assert c.client.get('/api/house/looks', headers=headers).status_code == 200
        look = '/api/house/looks/' + 'a' * 32 + '.glb'
        assert c.client.get(look, headers=headers).status_code == 404
        for path in ('/api/house/looks', look):
            assert c.client.put(path, headers=headers).status_code == 403
        expected = {
            ('GET', '/house/twin/bake-runner'),
            ('GET', '/api/house/bake-queue'),
            ('POST', '/api/house/bake-queue/launch-code'),
            ('POST', '/api/house/bake-queue/claim'),
            ('GET', '/api/house/bake-queue/jobs/{job_id}/house'),
            ('POST', '/api/house/bake-queue/jobs/{job_id}/progress'),
            ('POST', '/api/house/bake-queue/jobs/{job_id}/begin-commit'),
            ('POST', '/api/house/bake-queue/jobs/{job_id}/finish'),
            ('GET', '/api/house/twin'),
            ('GET', '/api/house/twin/revision'),
            ('GET', '/api/house/twin/rounds/{round_id}'),
            ('GET', '/api/house/twin/kit/{kit_id}'),
            ('GET', '/api/house/twin/stage'),
            ('GET', '/api/house/twin/neighbourhood'),
            ('GET', '/api/house/cooked'),
            ('GET', '/api/house/cooked-status'),
            ('GET', '/api/house/cooked/{key}/files/{id}'),
            ('PUT', '/api/house/cooked/{key}'),
            ('PUT', '/api/house/cooked/{key}/files/{id}'),
            ('GET', '/api/house/baked'),
            ('GET', '/api/house/baked/{key}'),
            ('PUT', '/api/house/baked/{key}'),
            ('GET', '/api/house/baked/{key}/{layer}.png'),
            ('GET', '/api/house/baked/{key}/points.bin'),
            ('GET', '/api/house/panel-tests'),
            ('PUT', '/api/house/baked/{key}/{layer}.png'),
            ('PUT', '/api/house/baked/{key}/points.bin'),
            ('GET', '/api/house/twin/light-looks'),
            ('GET', '/api/house/twin/materials/manifest'),
            ('GET', '/api/house/twin/materials/{id}/{file:path}'),
            ('GET', '/api/house/twin/imports'),
            ('GET', '/api/house/twin/imports/{asset_id}/{name:path}'),
            ('GET', '/api/house/twin/library/{asset_id}/{name:path}'),
            ('GET', '/api/house/twin/plants'),
            ('GET', '/api/house/twin/plant-mixes'),
            ('GET', '/api/house/models'),
            ('GET', '/api/house/models/{asset_id}'),
            ('GET', '/api/house/facades'),
            ('GET', '/api/house/neighborhood'),
            ('GET', '/api/house/atlases/{key}'),
            ('GET', '/api/house/looks'),
            ('GET', '/api/house/looks/{key}.glb'),
            ('HEAD', '/api/house/atlases/{key}'),
            ('PUT', '/api/house/atlases/{key}'),
            ('GET', '/api/house/bakes'),
            ('GET', '/api/house/bakes/{key}'),
            ('GET', '/api/house/bakes/{key}/{page}.png'),
            ('GET', '/api/house/bakes/{key}/grid/{name}.bin'),
            ('GET', '/api/house/bakes/{key}/raw/{name}.bin'),
            ('POST', '/api/house/bakes/{key}/raw/{name}.bin'),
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


def test_cancel_and_manifest_put_are_ordered():
    from services import twin_bakes
    for cancel_first in (True, False):
        seed()
        with Ctx() as c, patch.dict(twin_bakes._LEASES, clear=True):
            headers = {'X-Runner-Token': mint(c), 'X-Bake-Owner': 'cancel-test'}
            job = c.client.post(QUEUE, headers=c.mum, json={
                'round': ts.current_id(), 'key': KEY, 'publish': True}).json()
            path = QUEUE + '/jobs/' + job['id']
            runner = {'runner': 'cancel-test'}
            assert c.client.post(QUEUE + '/claim', headers=headers, json=current_runner('cancel-test')).status_code == 200
            url = '/api/house/bakes/' + KEY
            old = {'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True}
            assert c.client.put(url, headers=headers, json=old).status_code == 200
            if cancel_first:
                assert c.client.post(path + '/cancel', headers=c.mum).status_code == 200
            assert c.client.post(path + '/begin-commit', headers=c.mum, json=runner).status_code == 403
            assert c.client.post(path + '/begin-commit', headers=headers,
                                 json={'runner': 'other'}).status_code == 409
            response = c.client.post(path + '/begin-commit', headers=headers, json=runner)
            assert response.status_code == 200, response.text
            assert response.json() == {'commit': not cancel_first}
            if not cancel_first:
                assert c.client.post(path + '/cancel', headers=c.mum).status_code == 200
            progress = c.client.post(path + '/progress', headers=headers,
                                     json={**runner, 'done': 1, 'total': 1, 'phase': 'Saving'})
            assert progress.json() == {'cancel': cancel_first}
            manifest = {**old, 'bakeJob': job['id']}
            response = c.client.put(url, headers=headers, json=manifest)
            assert response.status_code == (409 if cancel_first else 200), response.text
            assert c.client.get(url, headers=headers).json() == (old if cancel_first else manifest)
            result = c.client.post(path + '/finish', headers=headers, json={**runner, 'ok': False}).json()
            assert result['state'] == ('cancelled' if cancel_first else 'done'), result
            assert result['publish_result'] is None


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
        result = c.client.post(QUEUE + '/claim', headers=headers, json=current_runner('pc-test'))
        assert result.status_code == 200 and result.json()['job']['id'] == job['id'], result.text
        assert result.json()['job']['force'] is True
        assert c.client.post(base + '/progress', headers=headers,
                             json={'runner': 'other', 'done': 0, 'total': 1, 'phase': 'bake'}).status_code == 409
        progress = {'runner': 'pc-test', 'done': 1, 'total': 1, 'phase': 'bake'}
        for invalid in ('lamp-a', [None], ['x' * 201], ['lamp-a'] * 401):
            assert c.client.post(base + '/progress', headers=headers,
                                 json={**progress, 'baked_ids': invalid}).status_code == 400
        result = c.client.post(base + '/progress', headers=headers, json={**progress, 'baked': 1})
        assert result.json() == {'cancel': False}, result.text
        active = c.client.get(QUEUE, headers=c.mum).json()['active']
        assert active['baked'] == 1 and 'baked_ids' not in active
        result = c.client.post(base + '/progress', headers=headers,
                               json={**progress, 'baked': 2, 'baked_ids': ['lamp-a', 'lamp-b']})
        assert result.json() == {'cancel': False}, result.text
        assert c.client.get(QUEUE, headers=c.mum).json()['active']['baked'] == 2
        again = c.client.post(QUEUE, headers=c.mum, json={'round': job['round'], 'key': KEY, 'publish': job['publish'],
                                                          'force': job['force']})
        assert again.status_code == 200 and again.json()['id'] == job['id'], again.text
        assert again.json()['baked'] == 2 and 'baked_ids' not in again.json()
        from services import twin_bake_queue
        with patch.object(twin_bake_queue, '_now', return_value=twin_bake_queue._now() + 121):
            resumed = c.client.post(QUEUE + '/claim', headers=headers, json=current_runner('pc-test'))
            assert resumed.json()['job']['id'] == job['id']
        lease = c.client.post('/api/house/bakes/' + KEY + '/lease', headers=headers, json={'owner': 'pc-test'})
        assert lease.status_code == 200, lease.text
        # The bake service validates real PNG bytes; reuse its tiny valid fixture.
        from test_twin_bakes import png
        page = c.client.post('/api/house/bakes/' + KEY + '/0.png', headers=headers, content=png())
        assert page.status_code == 200, page.text
        raw = '/api/house/bakes/' + KEY + '/raw/' + 'a' * 32 + '.bin'
        assert c.client.post(raw, headers=headers, content=b'RLS1lamp').status_code == 200
        assert c.client.get(raw, headers=headers).content == b'RLS1lamp'
        manifest = c.client.put('/api/house/bakes/' + KEY, headers=headers,
                                json={'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True})
        assert manifest.status_code == 200, manifest.text
        finish = {'runner': 'pc-test', 'ok': True, 'baked': 2}
        assert c.client.post(base + '/finish', headers=headers,
                             json={**finish, 'baked_ids': [42]}).status_code == 400
        result = c.client.post(base + '/finish', headers=headers,
                               json={**finish, 'baked_ids': ['lamp-b', 'lamp-c', 'lamp-c']})
        recent = c.client.get(QUEUE, headers=c.mum).json()['recent'][0]
        assert recent['baked'] == 3 and 'baked_ids' not in recent
        assert result.status_code == 200, result.text
        assert result.json()['state'] == 'done' and result.json()['publish_result'] == 'skipped-draft-changed'
        assert c.client.get(QUEUE + '/jobs/missing/house', headers=headers).status_code == 404


def test_finish_route_keeps_valid_mismatch_and_drops_bad_shape():
    from services import twin_bake_queue
    valid = {'key': 'runner', 'parts': [{'id': 'plan', 'label': 'Authored plan', 'key': 'abc'}]}
    for mismatch in (valid, {'key': [], 'parts': []}, {'key': 'runner', 'parts': [None]}):
        seed()
        with Ctx() as c:
            job = twin_bake_queue.enqueue(ts.current_id(), KEY, False, None)
            headers = {'X-Runner-Token': mint(c)}
            claimed = c.client.post(QUEUE + '/claim', headers=headers, json=current_runner('pc-test'))
            assert claimed.status_code == 200 and claimed.json()['job']['id'] == job['id']
            response = c.client.post(QUEUE + '/jobs/' + job['id'] + '/finish', headers=headers,
                                     json={'runner': 'pc-test', 'ok': False,
                                           'error': 'key-mismatch: runner', 'mismatch': mismatch})
            assert response.status_code == 200, response.text
            result = response.json()
            assert result['error'] == 'key-mismatch: runner'
            recent = c.client.get(QUEUE, headers=c.mum).json()['recent'][0]
            if mismatch == valid:
                assert result['mismatch'] == recent['mismatch'] == valid
            else:
                assert 'mismatch' not in result and 'mismatch' not in recent


def launch(c, token):
    response = c.client.post(QUEUE + '/launch-code', headers={'X-Runner-Token': token})
    assert response.status_code == 200, response.text
    return response.json()['code']


def test_launch_code_cookie_scope_and_identity_precedence():
    seed()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        token = mint(c)
        assert c.client.get('/house/twin/bake-runner', params={'runner_token': token}).status_code == 401
        code = launch(c, token)
        page = c.client.get('/house/twin/bake-runner', params={'runner_code': code})
        assert page.status_code == 200, page.text
        assert 'runner-status' in page.text and 'runner-scene' in page.text
        # A cook mounts the lamp layer, which needs somewhere to put its buttons.
        assert '<div id="twin-controls" hidden></div>' in page.text
        assert token not in page.text
        assert 'HttpOnly' in page.headers['set-cookie']
        assert 'Path=/' in page.headers['set-cookie']
        derived = auth.runner_page_cookie(hashlib.sha256(token.encode()).hexdigest())
        assert 'chf_bake_runner=' + derived in page.headers['set-cookie']
        assert token not in page.headers['set-cookie']
        assert c.client.get('/house/twin/bake-runner').status_code == 200
        assert c.client.post(QUEUE + '/claim', json={'runner': 'pc-test'}).status_code == 200
        # Templated runner routes resolve through scope['route'], not the raw path.
        assert c.client.post(QUEUE + '/jobs/nope/progress', json={}).status_code not in (401, 403)
        who = auth.identify({'cookie': 'chf_bake_runner=' + derived}, {})
        assert who['via'] == 'runner-cookie' and who.get('runner')
        with patch('services.twin_site.start_bearing_job'):
            shell = c.client.get('/house/twin')
        assert shell.status_code == 200, shell.text
        assert auth.check_request('GET', '/house/twin', {'cookie': 'chf_bake_runner=' + derived}, {}) is None
        for path in (QUEUE, '/api/settings'):
            assert c.client.post(path, json={}).status_code == 401
        c.extra['auth_enforce'] = False
        assert c.client.post(QUEUE, json={}).status_code == 403  # Handler also refuses in audit.
        c.extra['auth_enforce'] = True
        assert c.client.post(QUEUE + '/launch-code').status_code == 401  # Header required.
        for other in (c.panel, c.mum):
            headers = {k.lower(): v for k, v in other.items()}
            headers['cookie'] = 'chf_bake_runner=' + derived
            who = auth.identify(headers, {})
            assert not who.get('runner')
            assert who['tier'] == (auth.DEVICE if other is c.panel else auth.PARENT)
            assert c.client.get('/api/house/live', headers=other).status_code == 200
            headers['x-runner-token'] = token
            assert auth.identify(headers, {}) == {'tier': auth.PARENT, 'member': None, 'runner': True}
        # Even an existing cookie cannot rescue a spent or invalid code.
        for bad in (code, 'invalid'):
            assert c.client.get('/house/twin/bake-runner', params={'runner_code': bad}).status_code == 401
        c.client.cookies.clear()
        assert c.client.get('/house/twin/bake-runner').status_code == 401
        assert c.client.get('/api/house/twin', params={'runner_token': token}).status_code == 401


def test_launch_code_expiry_hash_storage_and_single_use():
    seed()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        token = mint(c)
        with patch.object(runner_launch.time, 'monotonic', return_value=100):
            code = launch(c, token)
        key = hashlib.sha256(code.encode()).hexdigest()
        assert code not in runner_launch._CODES and key in runner_launch._CODES
        with patch.object(runner_launch.time, 'monotonic', return_value=159):
            assert c.client.get('/house/twin/bake-runner', params={'runner_code': code}).status_code == 200
            assert c.client.get('/house/twin/bake-runner', params={'runner_code': code}).status_code == 401
            expired = launch(c, token)
        with patch.object(runner_launch.time, 'monotonic', return_value=219):
            assert c.client.get('/house/twin/bake-runner', params={'runner_code': expired}).status_code == 401
            launch(c, token)
            assert hashlib.sha256(expired.encode()).hexdigest() not in runner_launch._CODES
        # Consumption is atomic even if two page requests passed the guard.
        code = launch(c, token)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(lambda _: runner_launch.resolve(code, consume=True), range(2)))
        assert sum(value is not None for value in answers) == 1


def test_runner_cookie_app_root_and_rotation():
    from fastapi.testclient import TestClient
    import main
    seed()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        token = mint(c)
        code = launch(c, token)
        client = TestClient(main.app, root_path='/prefix', base_url='http://testserver/prefix/')
        try:
            page = client.get('house/twin/bake-runner', params={'runner_code': code})
            assert page.status_code == 200, page.text
            assert 'Path=/prefix/' in page.headers['set-cookie']
            assert client.post('api/house/bake-queue/claim', json={'runner': 'pc-test'}).status_code == 200
            assert client.get('config').status_code == 200
            outstanding = launch(c, token)
            mint(c)
            assert client.post('api/house/bake-queue/claim', json={'runner': 'pc-test'}).status_code == 401
            assert client.get('house/twin/bake-runner').status_code == 401
            assert c.client.get('/house/twin/bake-runner', params={'runner_code': outstanding}).status_code == 401
        finally:
            client.close()


def test_rotation_during_code_exchange_cannot_issue_a_new_token_cookie():
    seed()
    with Ctx() as c:
        token = mint(c)
        code = launch(c, token)
        original = runner_launch.resolve
        def rotate_on_consume(value, *, consume=False):
            result = original(value, consume=consume)
            if consume:
                storage.patch_settings({'bake_runner_token_hash': hashlib.sha256(b'rotated-test-token').hexdigest()})
            return result
        with patch.object(runner_launch, 'resolve', side_effect=rotate_on_consume):
            page = c.client.get('/house/twin/bake-runner', params={'runner_code': code})
        assert page.status_code == 401, page.text
        assert 'chf_bake_runner' not in page.headers.get('set-cookie', '')


def test_bad_runner_identity_in_audit_mode_returns_401():
    seed()
    with Ctx() as c:
        c.extra.update(auth_enforce=False, service_local_grace=False)
        mint(c)
        for headers in ({'X-Runner-Token': 'bad'}, {'cookie': 'chf_bake_runner=bad'}):
            response = c.client.post(QUEUE + '/claim', headers=headers, json={'runner': 'pc-test'})
            assert response.status_code == 401, response.text
            assert response.json()['detail'] == 'Runner token refused.'


def test_runner_actor_exact_cookie_names_and_valid_cookie_with_member():
    seed()
    with Ctx() as c:
        c.extra.update(auth_enforce=False, service_local_grace=False)
        token = mint(c)
        derived = auth.runner_page_cookie(hashlib.sha256(token.encode()).hexdigest())
        path = QUEUE + '/claim'
        for cookie in ('xchf_bake_runner=bad', 'other=chf_bake_runner=bad'):
            response = c.client.post(path, headers={'cookie': cookie}, json={'runner': 'pc-test'})
            assert response.status_code == 403, response.text
        for cookie, status in [('chf_bake_runner=bad', 401), ('chf_bake_runner=' + derived, 403)]:
            response = c.client.post(path, headers={**c.mum, 'cookie': cookie}, json={'runner': 'pc-test'})
            assert response.status_code == status, response.text


def test_cookie_cannot_grant_parent_rights_in_handlers_even_in_audit():
    from starlette.requests import Request
    import main
    seed()
    with Ctx() as c:
        c.extra.update(auth_enforce=False, service_local_grace=False)
        token = mint(c)
        cookie = 'chf_bake_runner=' + auth.runner_page_cookie(hashlib.sha256(token.encode()).hexdigest())
        request = Request({'type': 'http', 'method': 'GET', 'path': '/house/twin',
                           'query_string': b'', 'headers': [(b'cookie', cookie.encode())]})
        assert auth.identify_for(request) == {'tier': None, 'member': None}
        with patch('services.twin_site.start_bearing_job'):
            response = main.house_twin_page(request)
        assert response.context['twin_bake_parent'] is False
        for method, path in [('POST', QUEUE), ('GET', '/api/house/twin/glance'),
                             ('GET', '/api/house/twin/energy')]:
            request.scope.update(method=method, path=path)
            assert auth.identify_for(request)['tier'] is None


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
                page = c.client.get('/house/twin/bake-runner', headers={'X-Runner-Token': token})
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
        assert auth.identify({'cookie': cookies}, {}, method='GET',
                             path_template=QUEUE).get('runner') is True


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
                               'query_string': b'',
                               'headers': [(b'x-forwarded-proto', forwarded.encode()), (b'x-runner-token', token.encode())]})
            cookie = main.house_twin_bake_runner_page(request).headers['set-cookie']
            assert ('; Secure' in cookie) is secure, cookie
            assert 'Path=/' in cookie
        for key in ('runner_token', 'runner_code', 'bridge', 'bridge_secret'):
            url = f'GET /house/twin/bake-runner?{key}=synthetic&runner=pc'
            for message, args in [(url, ()), ('%s', (url,))]:
                record = logging.LogRecord('test', logging.INFO, '', 1, message, args, None)
                main._AccessLogTokens().filter(record)
                assert key + '=-&runner=pc' in record.getMessage()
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


def test_baked_queue_contract_through_runner_routes():
    from services import twin_bake_queue

    seed()
    with Ctx() as c:
        headers = {'X-Runner-Token': mint(c)}
        code = c.client.post(f'{QUEUE}/launch-code', headers=headers)
        assert code.status_code == 200 and code.json()['bridge'] is True
        page = c.client.get('/house/twin/bake-runner', headers=headers)
        assert page.status_code == 200
        assert f'window.chfBakerScripts = "{twin_bake_queue.baker_scripts()}"' in page.text
        body = {'round': ts.current_id(), 'key': KEY, 'kind': 'baked'}
        assert c.client.post(QUEUE, headers=c.mum, json={**body, 'force': True}).status_code == 400
        job = c.client.post(QUEUE, headers=c.mum, json=body).json()
        assert job['kind'] == 'baked'
        claim = current_runner('pc')
        assert c.client.post(f'{QUEUE}/claim', headers=headers, json=claim).json() == {'job': None}
        claim.update(kinds=['baked'], baker='ready', page_id='a' * 32)
        assert c.client.post(f'{QUEUE}/claim', headers=headers, json={**claim, 'page_id': []}).status_code == 400
        response = c.client.post(f'{QUEUE}/claim', headers=headers, json=claim)
        assert response.json()['job']['id'] == job['id']
        heartbeat = response.json()['job']['heartbeat']
        with patch.object(twin_bake_queue, '_now', return_value=heartbeat + 1):
            duplicate = c.client.post(f'{QUEUE}/claim', headers=headers, json={**claim, 'page_id': 'b' * 32})
            assert duplicate.json() == {'job': None}
        assert c.client.get(QUEUE, headers=headers).json()['runner']['baker'] == 'ready'
        baked_key = '9' * 32
        with patch.object(twin_bake_queue.twin_baked, 'manifest', return_value={'key': baked_key}):
            result = c.client.post(f'{QUEUE}/jobs/{job["id"]}/finish', headers=headers,
                                   json={'runner': 'pc', 'ok': True, 'bakedKey': baked_key}).json()
        assert result['state'] == 'done' and result['bakedKey'] == baked_key
        # Cooked begin-commit validates and stores cookedKey.
        ts.publish(ts.current_id(), KEY)
        cook = twin_bake_queue.request_cook()
        assert c.client.post(f'{QUEUE}/claim', headers=headers,
                             json={**current_runner('pc'), 'kinds': ['cooked']}).json()['job']['id'] == cook['id']
        assert c.client.post(f'{QUEUE}/jobs/{cook["id"]}/begin-commit', headers=headers,
                             json={'runner': 'pc'}).status_code == 400
        assert c.client.post(f'{QUEUE}/jobs/{cook["id"]}/begin-commit', headers=headers,
                             json={'runner': 'pc', 'cookedKey': 'bad'}).status_code == 400
        cooked_key = 'c' * 32
        ok = c.client.post(f'{QUEUE}/jobs/{cook["id"]}/begin-commit', headers=headers,
                           json={'runner': 'pc', 'cookedKey': cooked_key})
        assert ok.status_code == 200 and ok.json() == {'commit': True}
        assert twin_bake_queue.get(cook['id'])['cooked_key'] == cooked_key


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
