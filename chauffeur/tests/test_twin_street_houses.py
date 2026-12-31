"""Street workspaces use isolated files, including through ASGI thread pools."""
import os
import sys
import tempfile
import json
import base64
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
    asyncio.run(run())
    print('ok streaming ASGI scope, ingress conventions, reset and websocket refusal')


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
                    json={'op': {'op': 'set', 'piece': wall['id'],
                                 'field': 'thickness', 'value': wall['thickness'] + .1 * (step + 1)}})
                assert response.status_code == 200, response.text
            undo = c.client.post(prefix + '/api/house/twin/revert', headers=c.mum,
                                 json={'round': original['round']})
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
            assert street.open_work(ident)['template'] == builtin
            # Old workspaces did not record a base; resuming one uses the built-in.
            (street.root(ident) / 'work/base.json').unlink()
            assert street.open_work(ident)['template'] == builtin
            template = json.loads(street.builtins()[ident].read_text(encoding='utf-8'))
            light = (street.ASSETS / 'light' / (ident + '.bin')).read_bytes()
            body = {'round': opened['round'], 'template': template,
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
            assert second.json()['rev'] != rev
            assert not (street.root(ident) / (rev + '.json')).exists()
            assert not (street.root(ident) / (rev + '.bin')).exists()
            current_template = street.root(ident) / (second.json()['rev'] + '.json')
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


if __name__ == '__main__':
    main()
    test_asgi_stream()
    test_http()
    test_library_retains_shared_bytes()
