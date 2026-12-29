"""Baked light layers, exercising the store and actual route permissions."""
from copy import deepcopy
import json
import logging
import os
from pathlib import Path
import struct
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch
import zlib

from test_twin_bakes import Ctx
from test_twin_bake_runner_auth import mint
from services import twin_baked, twin_bakes, twin_store

BASE = '/api/house/baked'
KEYS = [f'{index:032x}' for index in range(5)]
LAYER = 'sky.png'
CHECK = TestCase()


def test_examples():
    examples = json.loads(Path('tests/twin_baked_examples.json').read_text(encoding='utf-8'))
    for point in ({}, {'pointRule': 1}):
        for fill in (None, 1, 0, 2, True, '1', 1.5):
            candidate = {**deepcopy(examples['base']), **point, **({} if fill is None else {'fillRule': fill})}
            if fill is None or type(fill) is int and fill == 1:
                assert twin_baked.validate_baked(candidate) is candidate
            else:
                with CHECK.assertRaises(ValueError):
                    twin_baked.validate_baked(candidate)
        with CHECK.assertRaises(ValueError):
            twin_baked.validate_baked({**deepcopy(examples['base']), **point, 'unknown': 1})
        with CHECK.assertRaises(ValueError):
            twin_baked.validate_baked({**deepcopy(examples['base']), **point, 'fillRule': None})
    for valid, changes in ((True, [{}, {'pointRule':1}, *examples['good']]), (False, [{'pointRule':0}, {'pointRule':True}, {'pointRule':2}, *examples['bad']])):
        for change in changes:
            body = deepcopy(examples['base'])
            if 'layer' in change:
                body['layers'][change['layer']].update(change['set'])
            elif 'model' in change:
                body['models'][change['model']].update(change['set'])
            else:
                body.update(change)
            if 'repeatGlow' in change:
                field = change['repeatGlow']['field']
                glow = body['layers'][change['layer']]['glow']
                glow[field] *= change['repeatGlow']['count']
            if change.get('reverse'):
                body['models'].reverse()
            if valid:
                assert twin_baked.validate_baked(body) is body
            else:
                with CHECK.assertRaises(ValueError, msg=str(change)):
                    twin_baked.validate_baked(body)


def png(width=64, height=64, extra=b'', color=2, interlace=0):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    header = struct.pack('>IIBBBBB', width, height, 8, color, 0, 0, interlace)
    image = zlib.compress(bytes(height * (1 + width * 3)))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + extra + chunk(b'IDAT', image) + chunk(b'IEND', b'')


def body(key, data, tiles=(0,), columns=1):
    return {'version': 1, 'key': key, 'inputs': 'f' * 32, 'layout': 'layout', 'page': 64,
            'pages': 1, 'vertexPages': 0, 'models': [], 'points': None,
            'layers': [{'id': 'sky', 'kind': 'sky', 'scale': 1 if tiles else 0, 'tiles': list(tiles),
                        'columns': columns, 'bytes': len(data)}]}


def test_current_key_cheap_checks():
    import shutil
    data = png()
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        root = Path(folder) / 'baked'
        first, second = KEYS[:2]
        twin_baked.save_layer(first, 'sky', data)
        twin_baked.save_manifest(first, body(first, data))
        assert twin_baked.current_key() == first
        original = Path.open
        opened = []
        def counted(path, *args, **kwargs):
            opened.append(path)
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', counted):
            assert twin_baked.current_key() == first
        assert not opened, opened
        twin_baked.save_layer(second, 'sky', data)
        assert twin_baked.current_key() == first  # New folder without a manifest.
        (root / second / 'baked.json').write_text(json.dumps(body(second, data)))
        stamp = time.time() + 10
        os.utime(root / second / 'baked.json', (stamp, stamp))
        assert twin_baked.current_key() == second
        (root / second / 'baked.json').write_text('{}')
        assert twin_baked.current_key() == first
        (root / second / 'baked.json').write_text(json.dumps(body(second, data)))
        os.utime(root / second / 'baked.json', (stamp + 10, stamp + 10))
        assert twin_baked.current_key() == second
        shutil.rmtree(root / second)
        assert twin_baked.current_key() == first
        (root / first / 'sky.png').unlink()
        assert twin_baked.current_key() == first
        assert twin_baked.manifest(first) is None
        assert twin_baked.current_key() is None
        assert twin_baked.current() is None



def test_current_key_retries_failed_layer_read():
    data = png()
    first, second = KEYS[:2]
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        root = Path(folder) / 'baked'
        twin_baked.save_layer(first, 'sky', data)
        twin_baked.save_manifest(first, body(first, data))
        assert twin_baked.current_key() == first
        twin_baked.save_layer(second, 'sky', data)
        twin_baked.save_manifest(second, body(second, data))
        stamp = time.time() + 10
        os.utime(root / second / 'baked.json', (stamp, stamp))
        original = Path.open
        failures = []
        def flaky(path, *args, **kwargs):
            if path == root / second / 'sky.png' and not failures:
                failures.append(path)
                raise PermissionError('temporary test failure')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', flaky):
            assert twin_baked.current_key() == first
            assert twin_baked.current_key() == second
        assert len(failures) == 1


def test_current_key_retries_missing_layer():
    data = png()
    key = KEYS[0]
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        directory = Path(folder) / 'baked' / key
        directory.mkdir(parents=True)
        manifest = directory / 'baked.json'
        manifest.write_text(json.dumps(body(key, data)), encoding='utf-8')
        def identity():
            stat = manifest.stat()
            return stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino
        before = identity()
        assert twin_baked.current_key() is None
        (directory / 'sky.png').write_bytes(data)
        assert identity() == before
        assert twin_baked.current_key() == key


def test_current_key_caches_no_manifests():
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        (Path(folder) / 'baked' / KEYS[0]).mkdir(parents=True)
        assert twin_baked.current_key() is None
        with patch.object(Path, 'open', side_effect=AssertionError('cached lookup opened a file')):
            assert twin_baked.current_key() is None


def test_store():
    key, second, third, fresh, stale = KEYS
    data = png()
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        root = Path(folder) / 'baked'
        for bad in ('../escape', key.upper() + 'A', None):
            with CHECK.assertRaises(ValueError):
                twin_baked.save_layer(bad, 'sky', data)
        with CHECK.assertRaises(ValueError):
            twin_baked.save_layer(key, '../sky', data)
        assert not root.exists()
        for kind in (b'gAMA', b'sRGB', b'iCCP', b'cHRM'):
            metadata = struct.pack('>I', 0) + kind + struct.pack('>I', zlib.crc32(kind))
            with CHECK.assertRaises(ValueError):
                twin_baked.save_layer(key, 'sky', png(extra=metadata))
        for wrong in (b'not a PNG', png(color=6), png(interlace=1), data[:-1]):
            with CHECK.assertRaises(ValueError):
                twin_baked.save_layer(key, 'sky', wrong)
        twin_baked.save_layer(key, 'sky', data)
        assert twin_baked.current() is None
        assert twin_baked.current_key() is None
        for wrong in (body(second, data), body(key, data + b'x'), body(key, data, columns=2),
                      body(key, b'', tiles=(), columns=0)):
            with CHECK.assertRaises(ValueError):
                twin_baked.save_manifest(key, wrong)
        assert twin_baked.manifest(key) is None
        twin_baked.save_layer(fresh, 'sky', data)
        twin_baked.save_layer(stale, 'sky', data)
        old = time.time() - 86401
        for path in ((root / stale), (root / stale / LAYER)):
            os.utime(path, (old, old))
        for item in (key, second, third):
            if item != key:
                twin_baked.save_layer(item, 'sky', data)
            twin_baked.save_manifest(item, body(item, data))
            assert twin_baked.current() == body(item, data)
            assert twin_baked.current_key() == item
        twin_baked.save_manifest(third, body(third, data))
        assert {p.name for p in root.iterdir()} == {second, third, fresh}
        assert twin_baked.read_layer(second, 'sky') == data
        (root / third / 'baked.json').write_text('{', encoding='utf-8')
        with CHECK.assertLogs(twin_baked.__name__, logging.WARNING) as logged:
            assert twin_baked.manifest(third) is None
            assert twin_baked.current() == body(second, data)
            assert twin_baked.current_key() == second
            assert twin_baked.manifest(third) is None
        assert len(logged.records) == 1
        (root / second / LAYER).unlink()
        assert twin_baked.current() is None
        twin_baked.save_manifest(key, body(key, b'', tiles=(), columns=0))
        assert twin_baked.current() == body(key, b'', tiles=(), columns=0)



def test_atlas_prune_protects_layouts_for_both_kept_manifests():
    published, draft, next_bake, *_ = KEYS
    layouts = [f'{index:032x}' for index in range(100, 104)]
    data = png()
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        atlas_root = Path(folder) / 'atlases'

        def store_layout(layout, index):
            key = 'baked-' + layout
            twin_bakes.save_atlas(key, bytes([index]))
            os.utime(atlas_root / key, (100 + index, 100 + index))

        def store_manifest(key, layout):
            twin_baked.save_layer(key, 'sky', data)
            twin_baked.save_manifest(key, {**body(key, data), 'layout': layout})

        for index, key in enumerate((published, draft)):
            store_layout(layouts[index], index)
            store_manifest(key, layouts[index])
        for index in (2, 3):
            store_layout(layouts[index], index)
        twin_bakes.prune([])
        for index, key in enumerate((published, draft)):
            manifest = twin_baked.manifest(key)
            assert twin_bakes.read_atlas('baked-' + manifest['layout']) == bytes([index])
        assert twin_bakes.read_atlas('baked-' + layouts[-1]) == b'\x03'

        store_manifest(next_bake, layouts[-1])
        twin_bakes.prune([])
        assert twin_baked.manifest(published) is None
        assert not twin_bakes.has_atlas('baked-' + layouts[0])
        assert twin_bakes.read_atlas('baked-' + layouts[1]) == b'\x01'


def test_manifest_cache():
    key, second, third, *_ = KEYS
    data = png()
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        twin_baked.save_layer(key, 'sky', data)
        twin_baked.save_manifest(key, body(key, data))
        with patch.object(twin_baked, 'validate_baked', wraps=twin_baked.validate_baked) as validate:
            assert twin_baked.read_layer(key, 'sky') == data
            twin_baked.manifest(key)['layers'][0]['tiles'].clear()
            twin_baked.current()['layers'].clear()
            assert twin_baked.read_layer(key, 'sky') == data
            assert twin_baked.manifest(key) == body(key, data)
            assert validate.call_count <= 1

            path = Path(folder) / 'baked' / key / 'baked.json'
            original = path.stat()
            path.write_text(json.dumps(body(key, data), indent=4), encoding='utf-8')
            os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
            assert twin_baked.read_layer(key, 'sky') == data
            assert validate.call_count <= 2
            assert validate.call_count >= 1

        for item in (second, third):
            twin_baked.save_layer(item, 'sky', data)
            twin_baked.save_manifest(item, body(item, data))
        assert not path.exists()
        assert path not in twin_baked._MANIFEST_CACHE
        assert twin_baked._manifest(path.parent) is None


def test_points():
    key = KEYS[0]
    data = zlib.compress(b'BPT1' + bytes(20))
    manifest = {**body(key, b'', tiles=(), columns=0), 'vertexPages': 1,
                'models': [{'id': 'furniture:a', 'first': 0, 'count': 4}],
                'points': {'bytes': len(data), 'raw': 24}}
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder), Ctx() as c:
        runner = {'X-Runner-Token': mint(c)}
        base = f'{BASE}/{key}'
        url = f'{base}/points.bin'
        assert c.client.put(base, headers=runner, json=manifest).status_code == 400
        assert c.client.get(url, headers=c.panel).status_code == 404
        assert c.client.put(url, headers=c.panel, content=data).status_code == 403
        for invalid in (b'invalid', zlib.compress(b'wrong magic'), data[:-1], data[:-1] + bytes([data[-1] ^ 1]),
                        data + b'x', data + data, zlib.compress(b'BPT1')):
            assert c.client.put(url, headers=runner, content=invalid).status_code == 400
        # Force several bounded reads, then test the exact raw limit and one byte over it.
        with patch.object(twin_baked, '_POINTS_CHUNK', 7), patch.object(twin_baked, '_MAX_POINTS_RAW_BYTES', 24):
            over = zlib.compress(b'BPT1' + bytes(21))
            assert c.client.put(url, headers=runner, content=over).status_code == 400
            assert c.client.put(url, headers=runner, content=data).json() == {'bytes': len(data)}
        assert c.client.get(url, headers=c.panel).status_code == 404
        absent = {**manifest, 'models': [], 'points': None}
        wrong = {**manifest, 'points': {'bytes': len(data) + 1, 'raw': 24}}
        wrong_raw = {**manifest, 'points': {'bytes': len(data), 'raw': 25}}
        for invalid in (absent, wrong, wrong_raw):
            assert c.client.put(base, headers=runner, json=invalid).status_code == 400
        assert c.client.put(base, headers=runner, json=manifest).status_code == 200
        for reader in (c.panel, c.mum, runner):
            response = c.client.get(url, headers=reader)
            assert response.status_code == 200 and response.content == data
            assert response.headers['cache-control'] == 'private, max-age=31536000, immutable'
        assert c.client.get(url).status_code == 401
        assert c.client.put(url, headers=runner, content=data).status_code == 409
        with patch.object(twin_baked, 'MAX_UPLOAD_BYTES', len(data) - 1):
            assert c.client.put(url, headers=runner, content=data).status_code == 413
        twin_baked.current()['points']['bytes'] = 0
        with patch.object(twin_baked, 'validate_baked', wraps=twin_baked.validate_baked) as validate:
            assert c.client.get(url, headers=c.panel).content == data
            assert validate.call_count == 0
        path = Path(folder) / 'baked' / key / 'points.bin'
        path.write_bytes(data + b'x')
        assert twin_baked.current() is None
        assert c.client.get(url, headers=c.panel).status_code == 404
        path.unlink()
        assert twin_baked.manifest(key) is None


def test_routes():
    key, second, *_ = KEYS
    data = png()
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder), Ctx() as c:
        runner = {'X-Runner-Token': mint(c)}
        assert c.client.get(BASE, headers=c.panel).status_code == 404
        revision = '/api/house/twin/revision'
        current = None
        for item, actor in ((key, c.mum), (second, runner)):
            manifest = f'{BASE}/{item}'
            layer = f'{manifest}/{LAYER}'
            payload = body(item, data)
            if actor is runner:
                env_layer = f'{manifest}/fill-env.png'
                assert c.client.put(env_layer, headers=actor, content=data).status_code == 200
                payload['layers'].append({**payload['layers'][0], 'id': 'fill-env', 'kind': 'fill-env'})
                atlas = '/api/house/atlases/baked-' + key
                assert c.client.put(atlas, headers=runner, content=b'baked layout').status_code == 200
                assert c.client.head(atlas, headers=c.panel).status_code == 200
            response = c.client.put(layer, headers=actor, content=data)
            assert response.status_code == 200, response.text
            assert c.client.get(layer, headers=c.panel).status_code == 404
            response = c.client.get(revision, headers=c.panel)
            assert response.status_code == 200, response.text
            assert response.json()['baked'] == current
            for method, url, kwargs in (
                    ('PUT', layer, {'content': data}),
                    ('PUT', manifest, {'json': payload})):
                assert c.client.request(method, url, headers=c.panel, **kwargs).status_code == 403
                response = c.client.request(method, url, headers=actor, **kwargs)
                assert response.status_code == 200, response.text
            current = item
            assert c.client.get(revision, headers=c.panel).json()['baked'] == current
            for reader in (c.panel, c.mum, runner):
                for url in (BASE, manifest):
                    response = c.client.get(url, headers=reader)
                    assert response.status_code == 200, response.text
                    assert response.json() == payload
                    assert response.headers['cache-control'] == 'no-cache'
                response = c.client.get(layer, headers=reader)
                assert response.status_code == 200 and response.content == data
                assert response.headers['content-type'] == 'image/png'
                assert response.headers['cache-control'] == 'private, max-age=31536000, immutable'
                if actor is runner:
                    assert c.client.get(env_layer, headers=reader).content == data
                    assert c.client.get(atlas, headers=reader).content == b'baked layout'
            assert c.client.put(layer, headers=actor, content=data).status_code == 409
        with patch.object(twin_baked, 'MAX_UPLOAD_BYTES', len(data) - 1):
            response = c.client.put(f'{BASE}/{KEYS[2]}/{LAYER}', headers=c.mum, content=data)
            assert response.status_code == 413 and 'upload' in response.json()['detail']
        assert c.client.get(BASE).status_code == 401


def test_fill_upgrade_atomic_routes_and_restart():
    old, new = png(), png(extra=struct.pack('>I', 0) + b'tEXt' + struct.pack('>I', zlib.crc32(b'tEXt')))
    points = zlib.compress(b'BPT1' + bytes(20))
    def payload(key, data, upgraded=False):
        value = body(key, data)
        value.update(vertexPages=1, models=[{'id': 'plant', 'first': 0, 'count': 1}], points={'bytes': len(points), 'raw': 24})
        value['layers'].append({**value['layers'][0], 'id': 'fill', 'kind': 'fill'})
        if upgraded: value['fillRule'] = 1
        return value
    with tempfile.TemporaryDirectory() as folder, patch.object(twin_store, 'DATA_DIR', folder):
        first, second = KEYS[:2]
        for name in ('sky', 'fill'): twin_baked.save_layer(first, name, old)
        twin_baked.save_points(first, points)
        before = payload(first, old)
        twin_baked.save_manifest(first, before)
        def unchanged():
            assert twin_baked.current() == before
            for name in ('sky', 'fill'): assert twin_baked.read_layer(first, name) == old
            assert twin_baked.read_points(first) == points
        unchanged()
        for name in ('sky', 'fill'):
            twin_baked.save_layer(second, name, new)
            unchanged()
        twin_baked.save_points(second, points)
        unchanged()
        after = payload(second, new, True)
        twin_baked.save_manifest(second, after)
        assert twin_baked.current() == after
        for name in ('sky', 'fill'): assert twin_baked.read_layer(first, name) == old
        assert twin_baked.read_points(first) == points


if __name__ == '__main__':
    test_fill_upgrade_atomic_routes_and_restart()
    test_current_key_retries_missing_layer()
    test_current_key_retries_failed_layer_read()
    test_current_key_caches_no_manifests()
    test_current_key_cheap_checks()
    test_points()
    test_examples()
    test_store()
    test_manifest_cache()
    test_atlas_prune_protects_layouts_for_both_kept_manifests()
    test_routes()
    print('Baked layer storage and routes passed.')
