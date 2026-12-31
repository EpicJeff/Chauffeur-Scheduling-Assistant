"""Street workspaces use isolated files, including through ASGI thread pools."""
import builtins
import contextlib
import os
import re
import sys
import tempfile
import json
import base64
import shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='street-houses-')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_store as store, twin_street_houses as street, twin_history


def test_asgi_stream():
    import asyncio
    from services.twin_street_scope import StreetScopeMiddleware
    async def run():
        release = asyncio.Event()
        first = asyncio.Event()
        scopes, messages = [], []
        async def app(scope, receive, send):
            scopes.append((scope, street.workspace.get()))
            await send({'type': 'http.response.start', 'status': 200, 'headers': []})
            await send({'type': 'http.response.body', 'body': b'first', 'more_body': True})
            await release.wait()
            await send({'type': 'http.response.body', 'body': b'last'})
        async def send(message):
            messages.append(message)
            if message.get('body') == b'first':
                first.set()
        async def receive():
            return {'type': 'http.request'}
        middleware = StreetScopeMiddleware(app)
        for root in ('', '/api/ingress/test'):
            for included in (False, True):
                first.clear(); release.clear()
                path = '/house/street/ranch_a/api/stream'
                if 'ranch_a' not in street.builtins():
                    path = '/house/street/' + next(iter(street.builtins())) + '/api/stream'
                raw_path = ((root if included else '') + path).encode()
                if included:
                    before_id, tail = raw_path.split(b'/street/', 1)
                    raw_path = before_id + b'/street/%' + format(tail[0], '02X').encode() + tail[1:]
                task = asyncio.create_task(middleware({'type': 'http', 'path': (root if included else '') + path,
                    'raw_path': raw_path, 'root_path': root}, receive, send))
                await asyncio.wait_for(first.wait(), 2)
                assert not task.done(), 'the first chunk arrived before stream completion'
                assert street.workspace.get() is None
                assert scopes[-1][1] in street.builtins()
                assert scopes[-1][0]['path'] == '/api/stream'
                assert scopes[-1][0]['raw_path'] == b'/api/stream'
                release.set(); await task
        messages.clear()
        await middleware({'type': 'websocket', 'path': path, 'root_path': ''}, receive, send)
        assert messages == [{'type': 'websocket.close', 'code': 1008}]
        assert street.workspace.get() is None
        # S2: redirects emitted inside the prefix never leave the prefix.
        async def redirecting_app(scope, receive, send):
            loc = b'http://testserver' + scope.get('root_path', '').encode() + b'/api/house/twin'
            await send({'type': 'http.response.start', 'status': 307, 'headers': [(b'location', loc)]})
            await send({'type': 'http.response.body', 'body': b''})
        redir_mw = StreetScopeMiddleware(redirecting_app)
        ident = 'ranch_a' if 'ranch_a' in street.builtins() else next(iter(street.builtins()))
        for root in ('', '/api/ingress/test'):
            messages.clear()
            await redir_mw({'type': 'http', 'path': f'{root}/house/street/{ident}/api/house/twin',
                            'raw_path': f'{root}/house/street/{ident}/api/house/twin'.encode(),
                            'root_path': root, 'headers': [(b'host', b'testserver')]}, receive, send)
            start = next(m for m in messages if m['type'] == 'http.response.start')
            loc = dict(start['headers'])[b'location'].decode()
            assert loc == f'http://testserver{root}/house/street/{ident}/api/house/twin', loc
    asyncio.run(run())
    print('ok streaming ASGI scope, ingress conventions, reset, redirect confinement and websocket refusal')


def test_library_retains_shared_bytes():
    from services import twin_materials, twin_imports
    material = twin_materials.create({'name': 'Shared material'}, 'test')
    data = json.dumps({'asset': {'version': '2.0'}, 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
        'accessors': [{'count': 3}]}).encode()
    asset = twin_imports.create({'scene.gltf': data}, 'Shared model', 'furniture')
    token = street.workspace.set(next(iter(street.builtins())))
    try:
        assert twin_materials.delete(material['id'], 'test')['archived']
        twin_imports.delete(asset['id'])
        assert twin_imports.get(asset['id'])['archived']
        assert (twin_imports.root() / asset['id'] / 'scene.gltf').read_bytes() == data
    finally:
        street.workspace.reset(token)
    print('ok shared Library deletion archives without purging bytes')


def test_http():
    from test_twin_ha_routes import Ctx, seed
    from services import twin_street_scope, twin_house_saves, twin_neighbourhood
    import main as app_module
    from fastapi.testclient import TestClient
    seed()
    # Include saved houses and bake bytes in the household snapshot.
    twin_house_saves.save_current('Snapshot', 'test')
    bake = Path(store.DATA_DIR) / 'bakes/test.bin'
    bake.parent.mkdir(exist_ok=True); bake.write_bytes(b'household bake')
    store.published_id()
    before = deepcopy(store.storage.get_settings().get('house_twin'))
    def snapshot():
        return {str(p.relative_to(store.DATA_DIR)): p.read_bytes()
                for name in ('rounds', 'houses', 'bakes')
                for p in (Path(store.DATA_DIR) / name).rglob('*') if p.is_file()}
    files = snapshot()
    ident = 'ranch_a'
    if ident not in street.builtins():
        ident = next(iter(street.builtins()))
    url = '/api/house/street-houses/' + ident
    prefix = '/house/street/' + ident
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        import logging
        logging.getLogger('httpx').setLevel(logging.WARNING)
        notices = []
        remove = store.add_change_listener(lambda: notices.append(True))
        try:
            neighbourhood_revision = twin_neighbourhood.revision()
            opened = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'})
            assert opened.status_code == 200, opened.text
            original = opened.json()
            state = c.client.get(prefix + '/api/house/editor/state', headers=c.mum)
            assert state.status_code == 200, state.text
            assert state.json()['plan'] == original['opened']
            assert state.json()['build'] is None and state.json()['published']['round'] is None
            for step in range(2):
                wall = original['opened']['buildings'][0]['walls'][0]
                response = c.client.post(prefix + '/api/house/editor/op', headers=c.mum,
                    json={'generation': original['generation'],
                          'op': {'op': 'set', 'piece': wall['id'],
                                 'field': 'thickness', 'value': wall['thickness'] + .1 * (step + 1)}})
                assert response.status_code == 200, response.text
            undo = c.client.post(prefix + '/api/house/twin/revert', headers=c.mum,
                                 json={'round': original['round'], 'generation': original['generation']})
            assert undo.status_code == 200, undo.text
            session = c.client.post(prefix + '/api/house/editor/session', headers=c.mum)
            assert session.status_code == 200, session.text
            assert not notices, 'workspace operations must not notify household listeners'
            assert twin_neighbourhood.revision() == neighbourhood_revision
            # Exhaust the actual route table; new routes default to refusal.
            for route in app_module.app.routes:
                if not route.path.startswith('/api/house'):
                    continue
                for method in getattr(route, 'methods', set()) - {'GET', 'HEAD', 'OPTIONS'}:
                    if twin_street_scope.allowed(method, route.path):
                        continue
                    path = __import__('re').sub(r'\{[^}]+\}', 'test', route.path)
                    response = c.client.request(method, prefix + path, headers=c.mum, json={})
                    assert response.status_code == 409, (method, route.path, response.status_code, response.text)
            for suffix in ['/api/house/twin/sources', '/api/house/editor/sheets',
                           '/api/house/editor/houses', '/api/house/editor/build/test',
                           '/api/house/editor/record', '/api/house/twin/draft']:
                response = c.client.get(prefix + suffix, headers=c.mum)
                assert response.status_code in (409, 405), (suffix, response.status_code)
            assert c.client.get('/house/street/unknown/api/house/editor/state', headers=c.mum).status_code == 404
            assert c.client.get(prefix + '/house/editor/', headers=c.mum).status_code == 200
            assert c.client.get(prefix + '/static/twin/neighbourhood/view.js').status_code == 200
            # Both ingress scope conventions occur (root included in path, or stripped).
            for full in (False, True):
                ingress = '/api/hassio_ingress/test'
                client = TestClient(app_module.app, root_path=ingress)
                response = client.get((ingress if full else '') + prefix + '/api/house/editor/state', headers=c.mum)
                assert response.status_code == 200, response.text
                assert response.json()['plan'] == original['opened']
            ids = list(street.builtins())[:2]
            for item in ids:
                street.open_work(item, 'original')
            def read(item):
                for _ in range(3):
                    response = c.client.get('/house/street/' + item + '/api/house/editor/state', headers=c.mum)
                    assert response.status_code == 200, response.text
                    assert response.json()['plan'] == street.opened_plan(item)
                    assert street.workspace.get() is None
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(read, ids))
            assert snapshot() == files
            assert store.storage.get_settings().get('house_twin') == before
            # Read audiences: people and panels can view copies, management is parent-only.
            for audience, headers in [('child', c.kid), ('viewer', c.visitor), ('panel', c.panel), ('signed-out', {})]:
                for method, path in [('GET', '/api/house/street-houses'), ('POST', url + '/open'),
                                     ('PUT', url), ('DELETE', url)]:
                    assert c.client.request(method, path, headers=headers, json={}).status_code in (401, 403)
                expected = 200 if headers else 401
                response = c.client.get('/api/house/twin/street-houses', headers=headers)
                assert response.status_code == expected, (audience, response.status_code, response.text)
            # Saving and publication occur outside the workspace, with one ordinary notice.
            opened = street.open_work(ident, 'original')
            builtin = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
            assert opened['template'] == builtin
            assert opened['opened']['buildings'][0]['name'] == street.plan_name(ident)
            assert json.loads((street.root(ident) / 'work/base.json').read_text(encoding='utf-8')) == builtin
            assert street.open_work(ident)['template'] == builtin and opened['saved'] is None
            # Old workspaces did not record a base; resuming one uses the built-in.
            (street.root(ident) / 'work/base.json').unlink()
            assert street.open_work(ident)['template'] == builtin
            template = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
            light = (street.ASSETS / 'light' / (ident + '.bin')).read_bytes()
            body = {'round': opened['round'], 'generation': opened['generation'], 'template': template,
                    'light': base64.b64encode(light).decode(), 'thumbnail': None}
            repaired = deepcopy(template)
            repaired['plan']['buildings'][0]['walls'] = 'invalid walls'
            large = deepcopy(template); large['source'] = {'note': 'x' * (2 * 1024 * 1024)}
            import struct
            header_size = struct.unpack('<I', light[4:8])[0]
            header = json.loads(light[8:8 + header_size]); header['id'] = 'wrong-id'
            raw = json.dumps(header).encode(); raw += b' ' * (-len(raw) % 4)
            wrong_id = struct.pack('<II', 0x314c424e, len(raw)) + raw + light[8 + header_size:]
            assert c.client.put(url, headers=c.mum, json={**body, 'round': -1}).status_code == 409
            nonfinite = deepcopy(body); nonfinite['template']['frontage_ft'] = float('nan')
            assert c.client.put(url, headers={**c.mum, 'Content-Type': 'application/json'},
                                content=json.dumps(nonfinite)).status_code == 400
            for changed in ({'light': 'bad'}, {'template': {**template, 'optional': ['extra']}},
                            {'template': {**template, 'plan': {**template['plan'], 'buildings': template['plan']['buildings'] * 2}}},
                            {'light': base64.b64encode(b'wrong header').decode()},
                            {'light': base64.b64encode(wrong_id).decode()},
                            {'template': repaired}, {'template': large},
                            {'template': {**template, 'unknown': True}},
                            {'light': 'A' * (2 * 1024 * 1024)}):
                assert c.client.put(url, headers=c.mum, json={**body, **changed}).status_code == 400
            import io
            from PIL import Image
            image_bytes = io.BytesIO()
            Image.new('RGB', (128, 96), 'white').save(image_bytes, format='PNG')
            body['thumbnail'] = 'data:image/png;base64,' + base64.b64encode(image_bytes.getvalue()).decode()
            assert 'thumbnail' not in next(r for r in street.list_plans() if r['id'] == ident)
            initial_revision = street.revision()
            saved = c.client.put(url, headers=c.mum, json=body)
            assert saved.status_code == 200, saved.text
            rev = saved.json()['rev']
            listed = c.client.get('/api/house/street-houses', headers=c.mum).json()
            row = next(r for r in listed if r['id'] == ident)
            assert row['thumbnail'] == body['thumbnail'] and row['name'] == street.plan_name(ident)
            for headers in (c.kid, c.panel, c.visitor):
                assert c.client.get('/api/house/street-houses', headers=headers).status_code == 403
            assert 'thumbnail' not in street.copies()['copies'][0]
            assert street.revision() != initial_revision
            assert twin_neighbourhood.revision() != neighbourhood_revision
            binary_url = '/api/house/twin/street-houses/' + ident + '/' + rev + '.bin'
            response = c.client.get(binary_url, headers=c.panel)
            assert response.status_code == 200 and response.content == light
            assert response.headers['cache-control'] == 'private, max-age=31536000, immutable'
            for headers in (c.kid, c.visitor):
                assert c.client.get(binary_url, headers=headers).status_code == 200
            assert c.client.get(binary_url).status_code == 401
            modified = deepcopy(body); modified['template']['frontage_ft'] += 1
            real_atomic = store.atomic_json
            def fail_pointer(target, value):
                if Path(target).name == 'copy.json':
                    raise OSError('injected pointer failure')
                return real_atomic(target, value)
            with patch.object(store, 'atomic_json', side_effect=fail_pointer):
                try:
                    street.save_copy(ident, modified)
                except OSError:
                    pass
                else:
                    raise AssertionError('failure was not exercised')
            assert c.client.get(binary_url, headers=c.mum).content == light
            second = c.client.put(url, headers=c.mum, json=modified)
            assert second.status_code == 200, second.text
            rev2 = second.json()['rev']
            assert rev2 != rev
            assert not (street.root(ident) / (rev + '.json')).exists()
            # N1: keep the previous light file for one revision so a view reading the previous list still loads it.
            assert (street.root(ident) / (rev + '.bin')).exists()
            assert c.client.get(binary_url, headers=c.mum).status_code == 200
            assert c.client.get(binary_url, headers=c.mum).content == light
            third_body = deepcopy(modified); third_body['template']['frontage_ft'] += 1
            third = c.client.put(url, headers=c.mum, json=third_body)
            assert third.status_code == 200, third.text
            rev3 = third.json()['rev']
            assert rev3 not in (rev, rev2)
            assert not (street.root(ident) / (rev + '.bin')).exists()
            assert c.client.get(binary_url, headers=c.mum).status_code == 404
            assert c.client.get('/api/house/twin/street-houses/' + ident + '/' + rev2 + '.bin', headers=c.mum).status_code == 200
            assert c.client.get('/api/house/twin/street-houses/' + ident + '/' + rev3 + '.bin', headers=c.mum).status_code == 200
            current_template = street.root(ident) / (rev3 + '.json')
            content = current_template.read_bytes()
            current_template.write_bytes(b'corrupt')
            damaged = c.client.get('/api/house/twin/street-houses', headers=c.mum)
            assert damaged.status_code == 200
            assert ident not in [row['id'] for row in damaged.json()['copies']]
            current_template.write_bytes(content)
            assert c.client.delete(url, headers=c.mum).status_code == 200
            assert street.revision() == initial_revision
            assert twin_neighbourhood.revision() == neighbourhood_revision
            assert snapshot() == files
            assert store.storage.get_settings().get('house_twin') == before
        finally:
            remove()
    print('ok HTTP isolation, route refusal, ingress, concurrency, auth, atomic copies')


def main():
    before = store.storage.get_settings().get('house_twin')
    notices = []
    remove = store.add_change_listener(lambda: notices.append(True))
    try:
        for ident in street.builtins():
            assert set(json.loads(street.builtins()[ident].read_text(encoding='utf-8'))) <= street.HEADERS
            opened = street.open_work(ident, 'original')
            token = street.workspace.set(ident)
            try:
                assert store.current_id() == opened['round']
                assert store.current() == opened['opened']
                assert not store.published_id()
                assert twin_history.start_session('test') == {'cleaned': 0, 'saved': None}
                assert not street.twin_plan.normalize(opened['opened'])[1], ident
            finally:
                street.workspace.reset(token)
        ids = list(street.builtins())[:2]
        def read(ident):
            token = street.workspace.set(ident)
            try:
                for _ in range(5):
                    assert store.current() == street.opened_plan(ident)
            finally:
                street.workspace.reset(token)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(read, ids))
        assert store.storage.get_settings().get('house_twin') == before
        assert not notices
        assert street.workspace.get() is None
    finally:
        remove()
    print('ok street workspace isolation and all built-in plans')


def test_m2_delete_and_incomplete_workspaces():
    from test_twin_ha_routes import Ctx, seed
    seed()
    ident = 'ranch_b' if 'ranch_b' in street.builtins() else next(iter(street.builtins()))
    url = '/api/house/street-houses/' + ident
    prefix = '/house/street/' + ident
    light = (street.ASSETS / 'light' / (ident + '.bin')).read_bytes()
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        # 1. Open, then DELETE while stale tab is open; stale GET must not write work/state.json.
        opened = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'})
        assert opened.status_code == 200, opened.text
        assert c.client.delete(url, headers=c.mum).status_code == 200
        assert not (street.root(ident) / 'work').exists()
        stale = c.client.get(prefix + '/api/house/editor/state', headers=c.mum)
        assert stale.status_code == 409, (stale.status_code, stale.text)
        assert 'reset' in stale.json()['detail'].lower(), stale.text
        assert not (street.root(ident) / 'work').exists(), 'a read in a workspace must never create the folder'
        assert not (street.root(ident) / 'work/state.json').exists(), 'a read must never write work/state.json'
        # Direct twin_store.place() inside a deleted workspace also never writes state.json.
        token = street.workspace.set(ident)
        try:
            store.place()
        finally:
            street.workspace.reset(token)
        assert not (street.root(ident) / 'work').exists()
        listed = c.client.get('/api/house/street-houses', headers=c.mum)
        assert listed.status_code == 200 and any(r['id'] == ident for r in listed.json())
        reopened = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'})
        assert reopened.status_code == 200 and reopened.json()['from'] == 'original'

        # 2. Atomic build in a temporary folder: failure after _append_round leaves no partial work/.
        assert c.client.delete(url, headers=c.mum).status_code == 200
        real_atomic = store.atomic_json
        def fail_baseline(target, value):
            if Path(target).name == 'baseline.json':
                raise OSError('disk full')
            return real_atomic(target, value)
        with patch.object(store, 'atomic_json', side_effect=fail_baseline):
            try:
                street.open_work(ident, 'original')
            except OSError:
                pass
            else:
                raise AssertionError('expected injected failure')
        assert not (street.root(ident) / 'work').exists(), 'failed open_work must not leave a partial work folder'

        # 3. Incomplete workspace: a missing baseline.json keeps the workspace; a missing opened.json falls back.
        opened = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'}).json()
        template = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
        template['frontage_ft'] += 1
        saved = c.client.put(url, headers=c.mum, json={'round': opened['round'], 'generation': opened['generation'],
            'template': template, 'light': base64.b64encode(light).decode(), 'thumbnail': None})
        assert saved.status_code == 200, saved.text
        (street.root(ident) / 'work/baseline.json').unlink()
        listed = c.client.get('/api/house/street-houses', headers=c.mum)
        assert listed.status_code == 200, listed.text
        row = next(r for r in listed.json() if r['id'] == ident)
        assert row['working'] is True and row['edited'] is True, 'without its marker a plan shows as unsaved'
        resumed = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'})
        assert resumed.status_code == 200 and resumed.json()['from'] == 'work', resumed.text
        (street.root(ident) / 'work/opened.json').unlink()
        fallback_copy = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'})
        assert fallback_copy.status_code == 200 and fallback_copy.json()['from'] == 'copy', fallback_copy.text
        # Corrupt copy.json too: list_plans still lists the plan and open_work('work') falls back to original.
        (street.root(ident) / 'work/opened.json').unlink()
        (street.root(ident) / 'copy.json').write_text('{not valid json', encoding='utf-8')
        listed = c.client.get('/api/house/street-houses', headers=c.mum)
        assert listed.status_code == 200, listed.text
        row = next(r for r in listed.json() if r['id'] == ident)
        assert row['edited'] is False and row['working'] is False
        fallback_orig = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'})
        assert fallback_orig.status_code == 200 and fallback_orig.json()['from'] == 'original', fallback_orig.text
        assert c.client.delete(url, headers=c.mum).status_code == 200
    print('ok M2 stale delete read, atomic workspace build, damaged list_plans and fallbacks')


def test_s1_generation_and_rounds_across_reset_and_delete():
    from test_twin_ha_routes import Ctx, seed
    seed()
    ident = 'ranch_b' if 'ranch_b' in street.builtins() else next(iter(street.builtins()))
    url = '/api/house/street-houses/' + ident
    prefix = '/house/street/' + ident
    light = (street.ASSETS / 'light' / (ident + '.bin')).read_bytes()
    template = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        tab_a = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'}).json()
        assert type(tab_a.get('generation')) is int and tab_a['generation'] >= 1
        state_a = c.client.get(prefix + '/api/house/editor/state', headers=c.mum).json()
        assert state_a['generation'] == tab_a['generation']
        wall = tab_a['opened']['buildings'][0]['walls'][0]
        op_a = c.client.post(prefix + '/api/house/editor/op', headers=c.mum,
            json={'generation': tab_a['generation'],
                  'op': {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.1}})
        assert op_a.status_code == 200, op_a.text
        round_a = op_a.json()['round']
        # Tab B resets to original and makes its own edit.
        tab_b = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'}).json()
        assert tab_b['generation'] > tab_a['generation']
        assert tab_b['round'] > round_a
        op_b = c.client.post(prefix + '/api/house/editor/op', headers=c.mum,
            json={'generation': tab_b['generation'],
                  'op': {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.2}})
        assert op_b.status_code == 200, op_b.text
        # Tab A's stale save, op, legacy edit and undo are all refused with 409.
        stale_save = c.client.put(url, headers=c.mum, json={
            'round': round_a, 'generation': tab_a['generation'], 'template': template,
            'light': base64.b64encode(light).decode(), 'thumbnail': None})
        assert stale_save.status_code == 409, (stale_save.status_code, stale_save.text)
        # Even if Tab A sends Tab B's round id with Tab A's old generation, generation refuses it.
        stale_gen_save = c.client.put(url, headers=c.mum, json={
            'round': op_b.json()['round'], 'generation': tab_a['generation'], 'template': template,
            'light': base64.b64encode(light).decode(), 'thumbnail': None})
        assert stale_gen_save.status_code == 409, (stale_gen_save.status_code, stale_gen_save.text)
        stale_op = c.client.post(prefix + '/api/house/editor/op', headers=c.mum,
            json={'generation': tab_a['generation'],
                  'op': {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.3}})
        assert stale_op.status_code == 409, (stale_op.status_code, stale_op.text)
        stale_edit = c.client.post(prefix + '/api/house/editor/edit', headers=c.mum,
            json={'generation': tab_a['generation'],
                  'edit': {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.3}})
        assert stale_edit.status_code == 409, (stale_edit.status_code, stale_edit.text)
        stale_undo = c.client.post(prefix + '/api/house/twin/revert', headers=c.mum,
            json={'round': tab_b['round'], 'generation': tab_a['generation']})
        assert stale_undo.status_code == 409, (stale_undo.status_code, stale_undo.text)
        # After DELETE and reopen, generation and round still advance past Tab B.
        assert c.client.delete(url, headers=c.mum).status_code == 200
        tab_c = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'}).json()
        assert tab_c['generation'] > tab_b['generation']
        assert tab_c['round'] > op_b.json()['round']
        assert c.client.delete(url, headers=c.mum).status_code == 200
    print('ok S1 generation and rounds survive reset and delete across save, op, edit and undo')


def test_s2_trailing_slash_and_s5_revert_during_build():
    from test_twin_ha_routes import Ctx, seed
    seed()
    ident = 'ranch_b' if 'ranch_b' in street.builtins() else next(iter(street.builtins()))
    url = '/api/house/street-houses/' + ident
    prefix = '/house/street/' + ident
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        opened = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'}).json()
        household_rounds = len(store.rounds())
        wall = opened['opened']['buildings'][0]['walls'][0]
        # S2: trailing slash inside the prefix answers 404 (not 307 to household).
        slash_op = c.client.post(prefix + '/api/house/editor/op/', headers=c.mum, follow_redirects=False,
            json={'op': {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.1}})
        assert slash_op.status_code == 404, (slash_op.status_code, slash_op.headers, slash_op.text)
        slash_get = c.client.get(prefix + '/api/house/twin/', headers=c.mum, follow_redirects=False)
        assert slash_get.status_code == 404, (slash_get.status_code, slash_get.headers)
        assert len(store.rounds()) == household_rounds, 'trailing slash must never edit household'
        assert c.client.get(prefix + '/house/editor/', headers=c.mum, follow_redirects=False).status_code == 200

        # S5: revert in a workspace succeeds while household build_running() is True.
        edited = c.client.post(prefix + '/api/house/editor/op', headers=c.mum,
            json={'generation': opened['generation'],
                  'op': {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.1}})
        assert edited.status_code == 200, edited.text
        with patch.object(store, 'build_running', lambda: True):
            ws_revert = c.client.post(prefix + '/api/house/twin/revert', headers=c.mum,
                json={'round': opened['round'], 'generation': opened['generation']})
            assert ws_revert.status_code == 200, ws_revert.text
            hh_round = store.rounds()[0]['id']
            hh_revert = c.client.post('/api/house/twin/revert', headers=c.mum, json={'round': hh_round})
            assert hh_revert.status_code == 400, (hh_revert.status_code, hh_revert.text)
        assert c.client.delete(url, headers=c.mum).status_code == 200
    print('ok S2 trailing slash 404 and S5 workspace revert during household build')


def test_s3_read_normalized_isolated_both_directions():
    from services import twin_edit
    foursquare = json.loads(street.builtins()['foursquare_a'].read_text(encoding='utf-8'))
    other = 'ranch_a' if 'ranch_a' in street.builtins() else next(k for k in street.builtins() if k != 'foursquare_a')
    def first_wall_op(plan):
        wall = plan['buildings'][0]['walls'][0]
        return {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + 0.1}

    # Baseline clean household edit on foursquare_a.
    store.storage.patch_settings({'house_twin': None})
    store._invalidate_reads()
    store.push_round(deepcopy(foursquare['plan']), 'draft')
    store._invalidate_reads()
    assert not store.current_is_normalized()
    clean_hh = twin_edit.save(first_wall_op(store.current()), 'test', generation=store.generation())['model']

    # Direction 1: street edit sets _READ_NORMALIZED=True, then read household foursquare_a.
    store.storage.patch_settings({'house_twin': None})
    store._invalidate_reads()
    store.push_round(deepcopy(foursquare['plan']), 'draft')
    street.open_work(other, 'original')
    token = street.workspace.set(other)
    try:
        twin_edit.save(first_wall_op(store.current()), 'test', generation=store.generation())
        assert store.current_is_normalized()
    finally:
        street.workspace.reset(token)
    # Read household via current_model() (switching _READ_KEY without _invalidate_reads).
    _ = store.current_model()
    assert not store.current_is_normalized(), '_READ_NORMALIZED leaked from street workspace to household'
    after_street_hh = twin_edit.save(first_wall_op(store.current()), 'test', generation=store.generation())['model']
    assert after_street_hh == clean_hh, 'household model drifted after street edit'

    # Baseline clean street edit on foursquare_a.
    street.delete('foursquare_a')
    street.open_work('foursquare_a', 'original')
    store._invalidate_reads()
    token = street.workspace.set('foursquare_a')
    try:
        assert not store.current_is_normalized()
        clean_ws = twin_edit.save(first_wall_op(store.current()), 'test', generation=store.generation())['model']
    finally:
        street.workspace.reset(token)

    # Direction 2: household edit sets _READ_NORMALIZED=True, then read street foursquare_a.
    street.delete('foursquare_a')
    street.open_work('foursquare_a', 'original')
    # Make a household edit so _READ_NORMALIZED becomes True for household.
    twin_edit.save(first_wall_op(store.current()), 'test', generation=store.generation())
    assert store.current_is_normalized()
    token = street.workspace.set('foursquare_a')
    try:
        _ = store.current_model()
        assert not store.current_is_normalized(), '_READ_NORMALIZED leaked from household to street workspace'
        after_hh_ws = twin_edit.save(first_wall_op(store.current()), 'test', generation=store.generation())['model']
    finally:
        street.workspace.reset(token)
    assert after_hh_ws == clean_ws, 'street workspace model drifted after household edit'
    street.delete('foursquare_a')
    street.delete(other)
    print('ok S3 _READ_NORMALIZED reset in both directions on foursquare_a')


def test_s4_library_delete_archives_street_copy_and_workspace_uses():
    from services import twin_materials, twin_imports, twin_edit, twin_plant_mixes
    ident = 'ranch_a' if 'ranch_a' in street.builtins() else next(iter(street.builtins()))
    light = (street.ASSETS / 'light' / (ident + '.bin')).read_bytes()
    gltf = json.dumps({'asset': {'version': '2.0'}, 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
        'accessors': [{'count': 3}]}).encode()

    # 1. Material used by saved street copy -> archived, folder kept.
    mat_copy = twin_materials.create({'name': 'Street copy stucco'}, 'test')
    opened = street.open_work(ident, 'original')
    tpl = deepcopy(json.loads(street.builtins()[ident].read_text(encoding='utf-8')))
    tpl['plan']['buildings'][0]['materials']['siding'] = {'id': mat_copy['id'], 'color': '#cccccc'}
    street.save_copy(ident, {'round': opened['round'], 'generation': opened['generation'],
                             'template': tpl, 'light': base64.b64encode(light).decode(), 'thumbnail': None})
    # Remove the workspace so ONLY the saved street copy references mat_copy.
    shutil.rmtree(street.root(ident) / 'work')
    res = twin_materials.delete(mat_copy['id'], 'test')
    assert res == {'archived': True}, res
    assert (twin_materials.root() / mat_copy['id'] / 'material.json').is_file()
    street.delete(ident)

    # 2. Material used only by an open street workspace -> archived, folder kept.
    mat_ws = twin_materials.create({'name': 'Street workspace siding'}, 'test')
    street.open_work(ident, 'original')
    token = street.workspace.set(ident)
    try:
        bid = store.current()['buildings'][0]['id']
        twin_edit.save({'op': 'set_material', 'building': bid, 'target': {'building': bid, 'role': 'siding'},
                        'material': {'id': mat_ws['id'], 'color': '#bbbbbb'}}, 'test', generation=store.generation())
    finally:
        street.workspace.reset(token)
    res = twin_materials.delete(mat_ws['id'], 'test')
    assert res == {'archived': True}, res
    assert (twin_materials.root() / mat_ws['id'] / 'material.json').is_file()
    street.delete(ident)

    # 3. Imported model used by a saved street copy -> archived, folder kept.
    imp_copy = twin_imports.create({'scene.gltf': gltf}, 'Street copy door', 'door')
    opened = street.open_work(ident, 'original')
    tpl = deepcopy(json.loads(street.builtins()[ident].read_text(encoding='utf-8')))
    door = next(o for o in tpl['plan']['buildings'][0]['openings'] if o.get('kind') == 'door')
    door['model'] = imp_copy['id']
    street.save_copy(ident, {'round': opened['round'], 'generation': opened['generation'],
                             'template': tpl, 'light': base64.b64encode(light).decode(), 'thumbnail': None})
    shutil.rmtree(street.root(ident) / 'work')
    twin_imports.delete(imp_copy['id'])
    assert twin_imports.get(imp_copy['id'])['archived'] is True
    assert (twin_imports.root() / imp_copy['id'] / 'scene.gltf').is_file()
    street.delete(ident)

    # 4. Imported model used by an open street workspace -> archived, folder kept.
    imp_ws = twin_imports.create({'scene.gltf': gltf}, 'Street ws chair', 'furniture')
    street.open_work(ident, 'original')
    token = street.workspace.set(ident)
    try:
        def place_item(model):
            b = model['buildings'][0]
            b.setdefault('items', []).append({'id': 'ws-item-1', 'asset': imp_ws['id'],
                                              'host': {'floor': b['rooms'][0]['id'], 'u': 0.5, 'v': 0.5}})
            return model
        store.update_model(place_item, 'edit', note='place imported model')
    finally:
        street.workspace.reset(token)
    twin_imports.delete(imp_ws['id'])
    assert twin_imports.get(imp_ws['id'])['archived'] is True
    assert (twin_imports.root() / imp_ws['id'] / 'scene.gltf').is_file()
    street.delete(ident)

    # 5. Imported plant used by a street workspace (and by a planting mix) -> archived, folder kept.
    imp_plant = twin_imports.create({'scene.gltf': gltf}, 'Street ws shrub', 'plant')
    street.open_work(ident, 'original')
    token = street.workspace.set(ident)
    try:
        def place_plant(model):
            model.setdefault('site', {}).setdefault('planting', []).append(
                {'id': 'ws-plant-1', 'kind': 'shrub', 'asset': imp_plant['id'], 'at': [5, 5], 'height': 3})
            return model
        store.update_model(place_plant, 'edit', note='place imported plant')
    finally:
        street.workspace.reset(token)
    twin_imports.delete(imp_plant['id'])
    assert twin_imports.get(imp_plant['id'])['archived'] is True
    assert (twin_imports.root() / imp_plant['id'] / 'scene.gltf').is_file()
    street.delete(ident)

    imp_mix_plant = twin_imports.create({'scene.gltf': gltf}, 'Mix shrub', 'plant')
    twin_plant_mixes.create({'name': 'Test mix', 'rows': [{'plant': {'asset': imp_mix_plant['id']}}]}, 'test')
    twin_imports.delete(imp_mix_plant['id'])
    assert twin_imports.get(imp_mix_plant['id'])['archived'] is True

    # 6. Unused material and unused import still purge completely.
    unused_mat = twin_materials.create({'name': 'Unused mat'}, 'test')
    assert twin_materials.delete(unused_mat['id'], 'test') == {'archived': False}
    assert not (twin_materials.root() / unused_mat['id']).exists()
    unused_imp = twin_imports.create({'scene.gltf': gltf}, 'Unused model', 'furniture')
    twin_imports.delete(unused_imp['id'])
    assert not (twin_imports.root() / unused_imp['id']).exists()
    print('ok S4 material, model and plant deletion archives street copy and workspace uses')


def plan_id(name='ranch_b'):
    return name if name in street.builtins() else next(iter(street.builtins()))


def in_workspace(ident, work):
    token = street.workspace.set(ident)
    try:
        return work()
    finally:
        street.workspace.reset(token)


def edit_wall(ident, by=.1):
    """One real edit in the workspace; returns its round number."""
    from services import twin_edit
    def work():
        wall = store.current()['buildings'][0]['walls'][0]
        return twin_edit.save({'op': 'set', 'piece': wall['id'], 'field': 'thickness',
                               'value': wall['thickness'] + by}, 'test', generation=store.generation())['round']
    return in_workspace(ident, work)


def files_under(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def copy_body(ident, opened, by=1):
    template = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
    template['frontage_ft'] += by
    light = (street.ASSETS / 'light' / (ident + '.bin')).read_bytes()
    return {'round': opened['round'], 'generation': opened['generation'], 'template': template,
            'light': base64.b64encode(light).decode(), 'thumbnail': None}


@contextlib.contextmanager
def failing_reads(name):
    """Refuse every read of a file with this name, as another program holding it would."""
    real_text, real_bytes, real_open = Path.read_text, Path.read_bytes, builtins.open
    def check(path):
        if isinstance(path, (str, Path)) and Path(path).name == name:
            raise PermissionError(13, 'The file is in use by another program', str(path))
    def read_text(self, *args, **kwargs):
        check(self)
        return real_text(self, *args, **kwargs)
    def read_bytes(self, *args, **kwargs):
        check(self)
        return real_bytes(self, *args, **kwargs)
    def opening(path, *args, **kwargs):
        check(path)
        return real_open(path, *args, **kwargs)
    with patch.object(Path, 'read_text', read_text), patch.object(Path, 'read_bytes', read_bytes), \
            patch.object(builtins, 'open', opening):
        yield


def open_refused(ident, name):
    with failing_reads(name):
        try:
            street.open_work(ident)
        except PermissionError:
            return
    raise AssertionError('open hid a failed read of ' + name)


def test_unsaved_edits_are_kept():
    ident = plan_id()
    folder = street.root(ident)
    street.delete(ident)

    # A missing or damaged unsaved-changes marker never costs the workspace.
    for damage in (None, '{cut off', '[]'):
        street.open_work(ident, 'original')
        edited = edit_wall(ident)
        rounds = files_under(folder / 'work/rounds')
        marker = folder / 'work/baseline.json'
        marker.unlink() if damage is None else marker.write_text(damage, encoding='utf-8')
        assert next(r for r in street.list_plans() if r['id'] == ident)['working'] is True
        again = street.open_work(ident)
        assert (again['from'], again['round']) == ('work', edited), again['from']
        assert files_under(folder / 'work/rounds') == rounds
        assert street._json(marker) == street.opened_plan(ident)
        assert next(r for r in street.list_plans() if r['id'] == ident)['working'] is True
        assert not (folder / 'work-damaged').exists()

    # A file that cannot be read just now is an error, changes nothing, and a retry works.
    street.save_copy(ident, copy_body(ident, street.open_work(ident)))
    edited = edit_wall(ident)
    before = files_under(folder)
    meta = street._meta_path().read_bytes()
    for name in ('state.json', 'opened.json', 'baseline.json', 'base.json', f'{edited}.json'):
        store._invalidate_reads()
        open_refused(ident, name)
        with failing_reads(name):
            assert any(r['id'] == ident for r in street.list_plans()), name
        assert files_under(folder) == before and street._meta_path().read_bytes() == meta, name
        again = street.open_work(ident)
        assert (again['from'], again['round']) == ('work', edited), name
    # The same holds for the saved copy and the counters while the workspace is rebuilt.
    aside = folder.parent / 'aside'
    os.rename(folder / 'work', aside)
    before = files_under(folder)
    for name in ('copy.json', street._pointer(ident)['rev'] + '.json', 'meta.json'):
        open_refused(ident, name)
        assert files_under(folder) == before and street._meta_path().read_bytes() == meta, name
    os.rename(aside, folder / 'work')
    assert street.open_work(ident)['round'] == edited

    # A workspace that really is damaged is set aside before the fallback; the next one replaces it.
    for damaged in ('opened.json', 'opened.json', 'state.json'):
        edit_wall(ident)
        if damaged == 'state.json':
            (folder / 'work/state.json').unlink()  # the rounds alone are still worth keeping
        else:
            (folder / 'work' / damaged).write_text('{cut off', encoding='utf-8')
        lost = files_under(folder / 'work')
        assert street.open_work(ident)['from'] == 'copy'
        assert files_under(folder / 'work-damaged') == lost, damaged
    # A swap that fails puts both folders back.
    edit_wall(ident)
    (folder / 'work/opened.json').write_text('[]', encoding='utf-8')
    before = files_under(folder)
    real_rename = os.rename
    def rename(source, target):
        source_name = Path(source).name
        if Path(target).name == 'work' and source_name.startswith('.work-') and not source_name.startswith('.work-old-'):
            raise PermissionError('in use')
        return real_rename(source, target)
    with patch.object(os, 'rename', rename):
        try:
            street.open_work(ident)
        except PermissionError:
            pass
        else:
            raise AssertionError('the failed swap was not exercised')
    assert files_under(folder) == before
    # Starting again from the original, and Use the original, remove everything.
    assert street.open_work(ident, 'original')['from'] == 'original'
    assert not (folder / 'work-damaged').exists()
    edit_wall(ident)
    (folder / 'work/opened.json').unlink()
    street.open_work(ident)
    assert (folder / 'work-damaged').is_dir()
    street.delete(ident)
    assert not folder.exists()
    print('ok unsaved edits: marker rebuilt, failed reads change nothing, damaged work set aside')


def test_failed_read_answers_over_http():
    from test_twin_ha_routes import Ctx, seed
    seed()
    ident = plan_id()
    url = '/api/house/street-houses/' + ident
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        assert c.client.post(url + '/open', headers=c.mum, json={'from': 'original'}).status_code == 200
        edited = edit_wall(ident)
        with failing_reads('opened.json'):
            answer = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'})
            assert answer.status_code == 503, (answer.status_code, answer.text)
            assert 'try again' in answer.json()['detail'].lower() and 'opened.json' not in answer.text
            assert c.client.get('/api/house/street-houses', headers=c.mum).status_code == 200
            # Every route of the open house says the same, and nothing is changed.
            work = '/house/street/' + ident + '/api/house/'
            generation = in_workspace(ident, store.generation)
            writes = {'twin/revert': {'round': edited, 'generation': generation},
                      'editor/op': {'op': {'op': 'none'}, 'generation': generation},
                      'editor/edit': {'edit': {'op': 'none'}, 'generation': generation}}
            answers = {path: c.client.get(work + path, headers=c.mum) for path in (
                'editor/state', 'twin', 'twin/revision', 'twin/stage', 'twin/fixes', f'twin/rounds/{edited}')}
            answers.update({path: c.client.post(work + path, headers=c.mum, json=body) for path, body in writes.items()})
            for path, answer in answers.items():
                assert answer.status_code == 503, (path, answer.status_code, answer.text)
                assert answer.json()['detail'] == 'The street house files could not be used just now. Try again.', path
        assert in_workspace(ident, store.current_id) == edited
        # Another program can take the file at the very moment the edit is undone,
        # after every earlier look at it went well.
        real, looks = street.workspace_ready, []
        def inside_the_lock(name):
            looks.append(store.LIFECYCLE._is_owned())
            if looks[-1]:
                raise PermissionError(13, 'The file is in use by another program')
            return real(name)
        with patch.object(street, 'workspace_ready', inside_the_lock):
            answer = c.client.post('/house/street/' + ident + '/api/house/twin/revert', headers=c.mum,
                                   json={'round': edited, 'generation': generation})
        assert (answer.status_code, answer.json()['detail']) == (503, 'The street house files could not be used just now. Try again.'), answer.text
        assert looks[-1] and in_workspace(ident, store.current_id) == edited
        answer = c.client.post(url + '/open', headers=c.mum, json={'from': 'work'}).json()
        assert (answer['from'], answer['round']) == ('work', edited)
        assert c.client.delete(url, headers=c.mum).status_code == 200
    print('ok a failed read answers with an error and a retry opens the same edits')


def test_generation_is_required():
    from test_twin_ha_routes import Ctx, seed
    seed()
    ident = plan_id()
    url = '/api/house/street-houses/' + ident
    prefix = '/house/street/' + ident
    def thicker(wall, by):
        return {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + by}
    with Ctx() as c:
        c.extra['service_local_grace'] = False
        opened = c.client.post(url + '/open', headers=c.mum, json={'from': 'original'}).json()
        change = thicker(opened['opened']['buildings'][0]['walls'][0], .2)
        edited = edit_wall(ident)
        body = copy_body(ident, {**opened, 'round': edited})
        body.pop('generation')
        requests = [('POST', prefix + '/api/house/editor/op', {'op': {**change, 'value': change['value'] + .1}}),
                    ('POST', prefix + '/api/house/editor/edit', {'edit': change}),
                    ('POST', prefix + '/api/house/twin/revert', {'round': opened['round']}),
                    ('PUT', url, body)]
        before = files_under(street.root(ident))
        for method, path, sent in requests:
            for extra in ({}, {'generation': None}, {'generation': opened['generation'] - 1}):
                answer = c.client.request(method, path, headers=c.mum, json={**sent, **extra})
                assert answer.status_code == 409, (path, extra, answer.status_code, answer.text)
                assert street.RESET_MESSAGE in answer.text, answer.text
        assert files_under(street.root(ident)) == before
        for method, path, sent in reversed(requests):
            answer = c.client.request(method, path, headers=c.mum, json={**sent, 'generation': opened['generation']})
            assert answer.status_code == 200, (path, answer.status_code, answer.text)
        # The household never needed one.
        wall = store.current()['buildings'][0]['walls'][0]
        first = store.current_id()
        for path, sent in (('editor/op', {'op': thicker(wall, .1)}), ('editor/edit', {'edit': thicker(wall, .2)}),
                           ('twin/revert', {'round': first})):
            answer = c.client.post('/api/house/' + path, headers=c.mum, json=sent)
            assert answer.status_code == 200 and 'generation' not in answer.json(), (path, answer.text)
        assert c.client.delete(url, headers=c.mum).status_code == 200
    print('ok a workspace write without its generation is refused; the household is unchanged')


def test_counters_survive_damaged_meta():
    from services import twin_edit
    ident, other = plan_id(), plan_id('bungalow_a')
    for damage in ('{cut off', '[]', 'null', json.dumps({ident: 3})):
        street.open_work(other, 'original')
        tab_a = street.open_work(ident, 'original')
        round_a = edit_wall(ident)
        street.delete(ident)
        street._meta_path().write_text(damage, encoding='utf-8')
        tab_b = street.open_work(ident)
        assert tab_b['generation'] > tab_a['generation'], (tab_a['generation'], tab_b['generation'])
        assert tab_b['generation'] < 2 ** 53, 'a browser keeps it exactly'
        round_b = edit_wall(ident)
        # Even where the round numbers meet again, the old tab is refused.
        before = files_under(street.root(ident))
        wall = tab_a['opened']['buildings'][0]['walls'][0]
        change = {'op': 'set', 'piece': wall['id'], 'field': 'thickness', 'value': wall['thickness'] + .3}
        stale = tab_a['generation']
        for work in (lambda: street.save_copy(ident, copy_body(ident, {**tab_a, 'round': round_b})),
                     lambda: street.save_copy(ident, copy_body(ident, {**tab_a, 'round': round_a})),
                     lambda: in_workspace(ident, lambda: twin_edit.save(change, 'test', generation=stale)),
                     lambda: in_workspace(ident, lambda: store.revert(tab_b['round'], generation=stale))):
            try:
                work()
            except store.StaleGeneration:
                pass
            else:
                raise AssertionError('an old tab wrote into the new workspace')
        assert files_under(street.root(ident)) == before
        # A plan whose entry was lost keeps counting from its own workspace.
        kept = in_workspace(other, lambda: (store.generation(), store.current_id()))
        again = street.open_work(other, 'original')
        assert again['generation'] > kept[0] and again['round'] > kept[1]
        # With the state unreadable too, the round files still say how far it got.
        last = edit_wall(ident)
        street._meta_path().write_text(damage, encoding='utf-8')
        (street.root(ident) / 'work/state.json').write_text('{cut off', encoding='utf-8')
        assert street.open_work(ident)['round'] > last
        street.delete(ident)
        street.delete(other)
    print('ok counters survive a damaged meta.json')


def test_valid_json_that_is_not_an_object():
    ident = plan_id()
    folder = street.root(ident)
    for text in ('[]', 'null', '3', '"text"'):
        for name in ('state', 'round', 'rounds list'):
            street.open_work(ident, 'original')
            edited = edit_wall(ident)
            state_file = folder / 'work/state.json'
            if name == 'rounds list':
                state = street._json(state_file)
                state['rounds'].insert(0, json.loads(text))
                state_file.write_text(json.dumps(state), encoding='utf-8')
            else:
                target = state_file if name == 'state' else folder / f'work/rounds/{edited}.json'
                target.write_text(text, encoding='utf-8')
            store._invalidate_reads()
            lost = files_under(folder / 'work')
            assert any(r['id'] == ident for r in street.list_plans()), (name, text)
            opened = street.open_work(ident)
            assert opened['from'] == 'original' and opened['round'] > edited, (name, text)
            assert files_under(folder / 'work-damaged') == lost
            street.delete(ident)
    print('ok state and round files that are not objects are handled as damaged')


def test_library_delete_is_quick_with_many_rounds():
    import time
    from services import twin_materials, twin_imports, twin_objects
    ids = list(street.builtins())[:14]
    for ident in ids:
        street.open_work(ident, 'original')
        rounds = street.root(ident) / 'work/rounds'
        content = next(p for p in rounds.glob('*.json') if not p.name.endswith('.state.json')).read_bytes()
        for number in range(1000, 1050):
            (rounds / f'{number}.json').write_bytes(content)
    material = twin_materials.create({'name': 'Never used'}, 'test')
    gltf = json.dumps({'asset': {'version': '2.0'}, 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}], 'accessors': [{'count': 3}]}).encode()
    asset = twin_imports.create({'scene.gltf': gltf}, 'Never used', 'plant')
    # Windows checks a new file for viruses when it is first read, which would
    # drown the search in the timing below: read them all once beforehand.
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(Path.read_bytes, [p for i in ids for p in (street.root(i) / 'work/rounds').glob('*.json')]))
    # Counted, not only timed: an id nobody uses parses no street file at all.
    with patch.object(json, 'loads', wraps=json.loads) as loads:
        started = time.perf_counter()
        assert not list(street.documents([material['id']]))
        assert not list(street.documents([asset['id']]))
        spent = time.perf_counter() - started
        assert loads.call_count == 0, loads.call_count
    started = time.perf_counter()
    assert twin_materials.delete(material['id'], 'test') == {'archived': False}
    middle = time.perf_counter()
    twin_imports.delete(asset['id'])
    ended = time.perf_counter()
    assert not (twin_imports.root() / asset['id']).exists()
    print(f'  {50 * len(ids)} rounds: two searches {spent:.2f} s, '
          f'material delete {middle - started:.2f} s, model delete {ended - middle:.2f} s')

    # A model written with its source prefix still counts as used, as does one only a set-aside workspace holds.
    used = twin_imports.create({'scene.gltf': gltf}, 'Prefixed shrub', 'plant')
    path = street.root(ids[0]) / 'work/rounds/1000.json'
    doc = json.loads(path.read_text(encoding='utf-8'))
    doc.setdefault('site', {}).setdefault('planting', []).append(
        {'id': 'p', 'kind': 'shrub', 'asset': 'polyhaven:' + used['id'], 'at': [1, 1]})
    path.write_text(json.dumps(doc), encoding='utf-8')
    assert twin_objects.placements(doc, used['id'])
    (street.root(ids[0]) / 'work/opened.json').unlink()
    street.open_work(ids[0])
    assert (street.root(ids[0]) / 'work-damaged/rounds/1000.json').is_file()
    twin_imports.delete(used['id'])
    assert twin_imports.get(used['id'])['archived'] is True
    for ident in ids:
        street.delete(ident)
    print('ok deleting a Library entry searches the text before parsing')


def test_a_copy_opens_without_faces_the_editor_cannot_keep():
    """The street needs both faces of a roofless wall; the editor draws one."""
    ident = plan_id()
    street.delete(ident)
    opened = street.open_work(ident, 'original')
    body = copy_body(ident, opened)
    body['template']['frontage_ft'] = 44.5
    walls = [w for w in body['template']['plan']['buildings'][0]['walls'] if w['exterior']]
    walls[0]['outside_faces'], walls[1]['outside_faces'] = ['right', 'left'], ['left']
    street.save_copy(ident, body)
    # Work goes on from the older house, but the street shows this size.
    assert street.open_work(ident)['saved'] == {'frontage_ft': 44.5, 'depth_ft': body['template']['depth_ft']}
    row = street.open_work(ident, 'copy')
    assert row['saved']['frontage_ft'] == 44.5
    shown = {w['id']: w.get('outside_faces') for w in row['opened']['buildings'][0]['walls']}
    assert shown[walls[0]['id']] is None and shown[walls[1]['id']] == ['left']
    kept = {w['id']: w.get('outside_faces') for w in row['template']['plan']['buildings'][0]['walls']}
    assert kept[walls[0]['id']] == ['right', 'left'], 'the next save still knows the saved house'
    for faces in ('right', [], ['bogus'], ['left', 'left']):
        broken = copy_body(ident, row)
        broken['template']['plan']['buildings'][0]['walls'][0]['outside_faces'] = faces
        try:
            street.save_copy(ident, broken)
        except ValueError as exc:
            assert 'outside faces' in str(exc), exc
        else:
            raise AssertionError(faces)
    street.delete(ident)
    print('ok a saved copy opens without faces the editor cannot keep')


def test_opening_keeps_the_outside_of_every_wall():
    """On all plans each outside wall opens with its siding where the street shows it."""
    from services.twin_porch_clip import inside
    import math

    def usual(b, w):
        outline = next(l['outline'] for l in b['levels'] if l['id'] == w['level'])
        (x0, y0), (x1, y1) = w['from'], w['to']
        n = math.hypot(x1 - x0, y1 - y0)
        return 'left' if inside(outline, [(x0 + x1) / 2 + (y1 - y0) / n * .1, (y0 + y1) / 2 - (x1 - x0) / n * .1]) else 'right'

    shows = lambda b, w: (w.get('outside_faces') or [usual(b, w)])[0]
    seen, marked = 0, []
    for ident in sorted(street.builtins()):
        shipped = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))['plan']['buildings'][0]
        street.delete(ident)
        row = street.open_work(ident, 'original')
        token = street.workspace.set(ident)
        try:
            assert store.current() == row['opened'], 'the editor starts from the same house'
        finally:
            street.workspace.reset(token)
        body, whole = row['opened']['buildings'][0], {w['id']: w for w in shipped['walls']}
        for wall in body['walls']:
            if not wall.get('exterior') or wall.get('kind') == 'separator':
                assert 'outside_faces' not in wall
                continue
            parent = whole[wall['id'] if wall['id'] in whole else re.sub(r'(~\d+)+$', '', wall['id'])]
            assert shows(body, wall) == shows(shipped, parent), (ident, wall['id'])
            seen += 1
            if 'outside_faces' in wall and 'outside_faces' not in parent:
                marked.append((ident, wall['id']))
        street.delete(ident)
    assert seen > 500 and ('foursquare_a', 'main-w1') in marked, (seen, marked)
    print(f'ok {seen} outside walls open the right way round, {len(marked)} of them marked: {marked}')


def test_leftovers_are_swept():
    ident = plan_id()
    folder = street.root(ident)
    street.delete(ident)
    opened = street.open_work(ident, 'original')
    first = street.save_copy(ident, copy_body(ident, opened, 1))['rev']
    second = street.save_copy(ident, copy_body(ident, opened, 2))['rev']
    strays = {'a' * 64 + '.json', 'b' * 64 + '.bin'}
    def litter():
        for name in ('.work-abc', '.work-old-def', 'work-damaged'):
            (folder / name / 'rounds').mkdir(parents=True, exist_ok=True)
            (folder / name / 'state.json').write_text('{}')
        for name in {'tmpabc', 'tmpabc.tmp'} | strays:
            (folder / name).write_bytes(b'left over')
    kept = {'work', 'work-damaged', 'copy.json', second + '.json', second + '.bin', first + '.bin'}
    litter()
    work = files_under(folder / 'work')
    street.open_work(ident)
    assert {p.name for p in folder.iterdir()} == kept
    assert files_under(folder / 'work') == work
    assert street.light_path(ident, first).is_file() and street.light_path(ident, second).is_file()
    litter()
    street.save_copy(ident, copy_body(ident, opened, 2))
    assert {p.name for p in folder.iterdir()} == kept
    # Without a readable pointer nobody knows which copy is current: leave the copies alone.
    litter()
    (folder / 'copy.json').write_text('{cut off', encoding='utf-8')
    street.open_work(ident)
    assert {p.name for p in folder.iterdir()} == kept | strays
    street.delete(ident)
    print('ok leftovers of a stopped open or save are removed')


def test_redirect_dot_segments():
    from services.twin_street_scope import _scope_location
    ident = plan_id()
    prefix = '/house/street/' + ident
    for root in ('', '/api/ingress/test'):
        home = root + prefix + '/house/editor'
        inside = root + prefix + '/api/house/twin'
        for origin in ('', 'http://testserver'):
            for given, expected in [
                    (prefix + '/api/../../../../../api/house/twin', home), (prefix + '/..', home),
                    (prefix + '/%2e%2E/%2e%2e/api/house/twin', home), (prefix + '/x/..\\..\\y', home),
                    ('/../api/house/twin', home), (prefix + '/../ranch_other/house/editor', home),
                    (prefix + '/a/../api/house/twin?x=1', inside + '?x=1'),
                    (prefix + '/a/./b/', root + prefix + '/a/b/'),
                    ('/api/x/../house/twin', inside),
                    (prefix + '/house/editor', home), ('/api/house/twin', inside)]:
                result = _scope_location(origin + root + given, root, ident, 'testserver')
                assert result in (expected, origin + expected), (origin + root + given, result, expected)
        assert _scope_location('../x', root, ident, 'testserver') == home
        assert _scope_location('x', root, ident, 'testserver') == root + prefix + '/x'
        assert _scope_location('http://elsewhere/x', root, ident, 'testserver') == home
    print('ok redirects resolve dot segments and stay inside the prefix')


if __name__ == '__main__':
    main()
    test_asgi_stream()
    test_http()
    test_library_retains_shared_bytes()
    test_m2_delete_and_incomplete_workspaces()
    test_s1_generation_and_rounds_across_reset_and_delete()
    test_s2_trailing_slash_and_s5_revert_during_build()
    test_s3_read_normalized_isolated_both_directions()
    test_s4_library_delete_archives_street_copy_and_workspace_uses()
    test_unsaved_edits_are_kept()
    test_failed_read_answers_over_http()
    test_generation_is_required()
    test_counters_survive_damaged_meta()
    test_valid_json_that_is_not_an_object()
    test_library_delete_is_quick_with_many_rounds()
    test_a_copy_opens_without_faces_the_editor_cannot_keep()
    test_opening_keeps_the_outside_of_every_wall()
    test_leftovers_are_swept()
    test_redirect_dot_segments()
