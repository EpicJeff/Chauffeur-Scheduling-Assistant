"""Panel measurements use invented data and the real enforced HTTP routes."""
import json
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

from test_twin_ha_routes import Ctx
from services import twin_store

URL = '/api/house/panel-tests'


def body(i=1):
    return {'id': f'{i:032x}', 'tier': 'low', 'gpu': 'Test GPU', 'state': 'running',
            'stage': 'rest', 'start_reason': 'settled', 'load_ms': 125,
            'lighting_state': 'baked', 'stages': [{'stage': 'rest', 'state': 'started'}]}


def test_cooked_contract():
    from copy import deepcopy
    from services.twin_panel_tests import validate, COOKED_STAGES
    cooked = {k: 1 for k in ('files', 'bytes', 'fetch_ms', 'sum_ms', 'upload_ms', 'compile_ms',
                            'longest_stall_ms', 'programs', 'geometries', 'textures', 'texture_bytes', 'buffer_bytes')}
    cooked.update(key='a'*12, longest_stall_in='buffer upload')
    payload = {**body(), 'tier': 'cooked', 'cooked': cooked,
               'stages': [{'stage': stage, 'state': 'completed', 'first_change_ms': 12,
                           'settled_light_ms': 50} for stage in COOKED_STAGES]}
    assert validate(payload) == payload
    assert validate({**payload, 'state': 'failed', 'failure_code': 'cooked-not-shown'})
    for key, value in [('key', 'private'), ('longest_stall_in', 'unknown'), ('bytes', -1),
                       ('bytes', True), ('bytes', float('inf')), ('bytes', 2**53), ('bytes', None), ('room', 'name')]:
        invalid=deepcopy(payload)
        invalid['cooked'][key]=value
        try:
            validate(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError((key,value))
    for name in ('no-reflections','no-textures'):
        try:
            validate({**body(), 'stage': name})
        except ValueError:
            pass
        else:
            raise AssertionError('Live stage list changed')


def test_validation_and_metadata():
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        c.extra['service_local_grace'] = False
        def post(value):
            return c.client.post(URL, headers={**c.panel, 'User-Agent': 'PanelTest/1'}, json=value)
        r = post(body())
        assert r.status_code == 200, r.text
        saved = r.json()
        assert saved['ua'] == 'PanelTest/1' and saved['gpu'] == 'Test GPU'
        assert saved['server_at'] and saved['created_at'] and saved['app_version']
        for enabled in (False, True):
            for showing in (False, True):
                payload = {**body(), 'neighbourhood_enabled': enabled, 'neighbourhood_showing': showing,
                           'stages': [{'stage': 'rest', 'state': 'started', 'neighbourhood_showing': showing}]}
                response = post(payload)
                assert response.status_code == 200, response.text
                assert response.json()['neighbourhood_enabled'] is enabled
                assert response.json()['neighbourhood_showing'] is showing
                assert response.json()['stages'][0]['neighbourhood_showing'] is showing
        for kind in ('plain', 'live-pending', 'live', 'baked'):
            response = post({**body(), 'plant_cards': kind})
            assert response.status_code == 200, response.text
            assert response.json()['plant_cards'] == kind
        for invalid in ('', 'unknown', 'live' * 100, None, 1, True, [], {}):
            assert post({**body(), 'plant_cards': invalid}).status_code == 400
        for value in (False, True):
            response = post({**body(), 'street_settled': value})
            assert response.status_code == 200, response.text
            assert response.json()['street_settled'] is value
        for flag in ('neighbourhood_enabled', 'neighbourhood_showing', 'street_settled'):
            for invalid in (1, 'true', None, []):
                assert post({**body(), flag: invalid}).status_code == 400
        for invalid in (1, 'true', None, []):
            assert post({**body(), 'stages': [{'stage': 'rest', 'state': 'started',
                                             'neighbourhood_showing': invalid}]}).status_code == 400
        details = {'reason': 'receivers-changed', 'pieces': 2, 'totalPieces': 4,
                   'vertices': 12, 'totalVertices': 24, 'names': ['yard: driveway'],
                   'updating': True, 'tryingAgain': True, 'fullLow': True}
        assert post({**body(), 'lighting_details': details}).json()['lighting_details'] == details
        cover = {'updating': True, 'lightCover': True, 'fullLow': False, 'pieces': 0, 'totalPieces': 4}
        assert post({**body(), 'lighting_details': cover}).json()['lighting_details'] == cover
        changes = {'gone': 1, 'added': 2, 'parent': 1, 'position': 1,
                   'material': 1, 'map': 1, 'alphaMap': 1, 'colour': 1}
        assert post({**body(), 'lighting_details': {'changed': changes}}).json()['lighting_details']['changed'] == changes
        assert post({**body(), 'state': 'failed', 'failure_code': 'baked-not-shown'}).status_code == 200
        for changed in ({'other': 1}, {'map': True}, {'map': 1.5}, {'map': 0},
                        {'map': -1}, {'map': 2**53}, [], None):
            assert post({**body(), 'lighting_details': {'changed': changed}}).status_code == 400, changed
        for bad in ({**details, 'extra': 1}, {**details, 'pieces': True},
                    {**details, 'pieces': 5}, {**details, 'vertices': 1.5},
                    {**details, 'names': ['x'] * 9},
                    {**details, 'names': ['bad\nname']}, {**details, 'updating': 1}):
            assert post({**body(), 'lighting_details': bad}).status_code == 400, bad
        for value in ({**body(), 'id': '../bad'}, {**body(), 'stage': 'unknown'},
                      {**body(), 'name': 'unwanted'}, {**body(), 'load_ms': True},
                      {**body(), 'stages': [{'stage': 'empty', 'state': 'completed', 'mean_ms': '5'}]},
                      {**body(), 'stages': [{'stage': 'empty', 'state': 'completed', 'memory': {'bad': 1}}]},
                      {**body(), 'stages': [{'stage': 'rest', 'state': 'started'}] * 13}):
            assert post(value).status_code == 400, value
        for stage in ('room-look', 'room-walk', 'home-update'):
            assert post({**body(), 'stage': stage, 'stages': [{'stage': stage, 'state': 'completed', 'updates': 5, 'update_ms': 2, 'update_worst_ms': 3, 'live_updates': 4, 'live_update_ms': 1}]}).status_code == 200
        assert post({**body(), 'stage': 'room-orbit'}).status_code == 400
        for number in ('NaN', 'Infinity', '-Infinity', '1e999', '1' + '0' * 1000):
            raw = json.dumps(body()).replace('125', number)
            assert c.client.post(URL, headers=c.panel, content=raw).status_code == 400
        assert c.client.post(URL, headers=c.panel, content=b'x' * 65537).status_code == 413
        assert c.client.post(URL, headers=c.panel, content=b'{').status_code == 400
        assert len(c.client.get(URL, headers=c.mum).json()) == 1


def test_loading_and_plain_reasons():
    from services import twin_panel_tests as store
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        def post(value):
            return c.client.post(URL, headers=c.panel, content=json.dumps(value))
        value = {**body(), 'lighting_state': 'failed',
                 'lighting_details': {'reason': 'No usable baked lighting'}}
        assert post(value).status_code == 200
        for reason in ('x' * 161, 'bad\nreason', '\ud800', '', None):
            assert post({**value, 'lighting_details': {'reason': reason}}).status_code == 400
        row = {'at_ms': 30000, 'frames': 30, 'median_ms': 1000, 'worst_ms': 1000,
               'script_ms': 7, 'draws': 12, 'triangles': 100,
               'memory': dict.fromkeys(('usedJSHeapSize', 'totalJSHeapSize', 'jsHeapSizeLimit'), 100),
               'lighting_state': 'failed', 'waiting_for': ['exposure', 'street'],
               'work': {k: dict.fromkeys(fields, 100) for k, fields in store.WORK.items()}}
        full = {**value, 'loading': [row] * 24, 'stages': [
            {**dict.fromkeys(store.NUMBERS, 100), 'stage': stage, 'state': 'completed',
             'memory': row['memory'], 'work': row['work'],
             'lighting_details': {'reason': 'x' * 160, 'names': ['x' * 160] * 8}}
            for stage in store.STAGES]}
        assert len(json.dumps(full).encode()) < store.MAX_BYTES
        assert post(full).status_code == 200
        for rows in ([{**row, 'extra': 1}], [{**row, 'waiting_for': ['unknown']}],
                     [{**row, 'waiting_for': ['street', 'street']}],
                     [{**row, 'at_ms': float('nan')}], [row] * 25, [{}]):
            assert post({**body(), 'loading': rows}).status_code == 400


def test_twenty_newest_update_and_atomic_write():
    from services import twin_panel_tests as store
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        for i in range(1, 23):
            assert c.client.post(URL, headers=c.panel, json=body(i)).status_code == 200
        runs = c.client.get(URL, headers=c.mum).json()
        assert len(runs) == 20 and [r['id'] for r in runs] == [f'{i:032x}' for i in range(22, 2, -1)]
        first = runs[0]
        update = {**body(22), 'state': 'finished', 'stages': [{'stage': 'rest', 'state': 'completed',
                  'mixed_hidden_triangles': 2, 'mixed_kept_triangles': 3, 'room_content': 4, 'frames': 5, 'mean_ms': 5000, 'gpu_ms': None, 'memory': None}]}
        r = c.client.post(URL, headers=c.panel, json=update)
        assert r.status_code == 200 and r.json()['created_at'] == first['created_at']
        assert len(c.client.get(URL, headers=c.mum).json()) == 20
        original = store.runs()
        with patch.object(Path, 'replace', side_effect=OSError('synthetic write failure')):
            try:
                store.save(body(23), ua='Test')
                assert False, 'expected write failure'
            except OSError:
                pass
        assert store.runs() == original
        assert not list(Path(tmp).glob('*.tmp'))


def test_block_measurements():
    from copy import deepcopy
    from services import twin_panel_tests as store
    block = {'at_ms': 1000, 'ms': 12000, 'call': 'getProgramParameter', 'program': '0123456789abcdef',
             'recent_programs': [{'id': '0123456789abcdef', 'name': 'Test', 'fragment_chars': 100,
                                  'linked_ms_ago': 5, 'drawn': False}],
             'first_draws': [{'id': '0123456789abcdef', 'name': 'Test'}],
             'upload_mb': 1.5, 'uploads': 2, 'links': 1}
    script = {'at_ms': 500, 'ms': 2000, 'blocking_ms': 1500,
              'scripts': [{'ms': 1900, 'name': 'render', 'file': 'twin_view.js', 'at': 42}]}
    payload = {**body(), 'frozen_ms': 581000, 'blocks': {'gl': [block] * 40,
               'totals': [{'call': 'getProgramParameter', 'count': 40, 'ms': 480000}],
               'script': [script] * 20}, 'loading': [{'at_ms': 30000}] * 24,
               'stages': [{'stage': stage, 'state': 'completed', 'blocked_ms': 12000} for stage in store.STAGES]}
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        def post(value):
            return c.client.post(URL, headers=c.panel, content=json.dumps(value))
        assert len(json.dumps(payload).encode()) < store.MAX_BYTES
        r = post(payload)
        assert r.status_code == 200, r.text
        for change in (lambda b: b.update(extra=1), lambda b: b.update(gl=[block] * 41),
                       lambda b: b.update(script=[script] * 21),
                       lambda b: b['gl'][0].update(extra=1),
                       lambda b: b['gl'][0].update(ms=None),
                       lambda b: b['gl'][0].update(ms=-1),
                       lambda b: b['gl'][0].update(uploads=True),
                       lambda b: b['gl'][0].update(call='unknown'),
                       lambda b: b['gl'][0].update(recent_programs=[block['recent_programs'][0]] * 7),
                       lambda b: b['gl'][0]['recent_programs'][0].update(name='x' * 61),
                       lambda b: b['gl'][0]['recent_programs'][0].update(drawn=1),
                       lambda b: b['gl'][0]['first_draws'][0].update(name='bad\nname'),
                       lambda b: b['script'][0]['scripts'][0].update(file='https://example.test/view.js'),
                       lambda b: b['script'][0]['scripts'][0].update(file='bad\x7fname'),
                       lambda b: b['script'][0]['scripts'][0].update(name='https://example.test/'),
                       lambda b: b['script'][0].update(scripts=[script['scripts'][0]] * 4)):
            value = deepcopy(payload)
            change(value['blocks'])
            assert post(value).status_code == 400, value['blocks']
        for value in (None, True, -1, float('inf')):
            assert post({**payload, 'frozen_ms': value}).status_code == 400


def test_access():
    from test_twin_bake_runner_auth import mint
    from services import auth
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        c.extra['service_local_grace'] = False
        runner = {'X-Runner-Token': mint(c)}
        assert ('GET', URL) in auth.RUNNER_ROUTES and ('POST', URL) not in auth.RUNNER_ROUTES
        for headers in (c.mum, c.panel, c.kid):
            assert c.client.post(URL, headers=headers, json=body()).status_code == 200
        for headers in (runner, {}):
            assert c.client.post(URL, headers=headers, json=body()).status_code in (401, 403)
        for headers in (c.mum, runner):
            assert c.client.get(URL, headers=headers).status_code == 200
        for headers in (c.panel, c.kid, {}):
            assert c.client.get(URL, headers=headers).status_code in (401, 403)
        assert not c.ha.calls, 'the panel test never actuates a device'


def test_damaged_storage_and_filtered_rows():
    from services import twin_panel_tests as store
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp):
        path = Path(tmp) / 'house_panel_tests.json'
        damaged = Path(tmp) / 'house_panel_tests.damaged.json'
        for raw in ('{', '', '[', '\udcff'):
            path.write_bytes(raw.encode('utf-8', errors='surrogatepass'))
            assert store.runs() == []
            assert damaged.read_bytes() == raw.encode('utf-8', errors='surrogatepass')
            saved = store.save(body())
            assert store.runs() == [saved]
        invalid = [None, [], {}, {'id': 'bad', 'created_at': 'bad'},
                   {'id': body()['id'], 'created_at': 123},
                   {'id': body()['id'], 'created_at': 'not a timestamp'}]
        path.write_text(json.dumps(invalid + [saved]), encoding='utf-8')
        assert store.runs() == [saved]
        with patch.object(store.os, 'fsync', wraps=store.os.fsync) as sync:
            store.save(body(2))
            assert sync.call_count == 1


def test_temporary_read_error_preserves_runs():
    from services import twin_panel_tests as store
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        store.save(body())
        path = Path(tmp) / 'house_panel_tests.json'
        before = path.read_bytes()
        read_text = Path.read_text
        def read(target, *args, **kwargs):
            if target == path:
                raise OSError('invented read failure')
            return read_text(target, *args, **kwargs)
        with patch.object(Path, 'read_text', read):
            assert store.runs() == []
            response = c.client.post(URL, headers=c.panel, json=body(2))
            assert response.status_code == 500, response.text
        assert path.read_bytes() == before
        assert not path.with_name('house_panel_tests.damaged.json').exists()


def test_invalid_unicode_and_deep_json():
    from services import twin_panel_tests as store
    with tempfile.TemporaryDirectory() as tmp, patch.object(twin_store, 'DATA_DIR', tmp), Ctx() as c:
        for bad in ({**body(), 'gpu': '\ud800'},
                    {**body(), 'lighting_details': {'names': ['\udfff']}},
                    {**body(), 'stages': [{'stage': 'rest', 'state': 'started',
                                         'lighting_details': {'names': ['\ud800']}}]}):
            response = c.client.post(URL, headers=c.panel, content=json.dumps(bad))
            assert response.status_code == 400, response.text
        response = c.client.post(URL, headers=c.panel, content='[' * 60000)
        assert response.status_code == 400
        value = store.save(body(), ua='Invented\ud800\nPanel\x7f')
        assert value['ua'] == 'InventedPanel'
        assert c.client.get(URL, headers=c.mum).status_code == 200


if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            try:
                fn()
                print('PASS', name)
            except Exception:
                failed += 1
                traceback.print_exc()
    raise SystemExit(bool(failed))
