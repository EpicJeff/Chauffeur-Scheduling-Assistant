import logging
import os
import struct
import time
from unittest import TestCase

from test_twin_bakes import Ctx
from services import twin_looks, twin_store


def test_store():
    base = '/api/house/looks'
    keys = [f'{i:032x}' for i in range(3)]
    glb = struct.pack('<4sII', b'glTF', 2, 12)

    glb_path = lambda key: twin_looks.root() / f'{key}.glb'
    row = {'asset': 'import-table', 'bytes': len(glb), 'width': 16, 'height': 16,
           'triangles': 8, 'draws': 1, 'density': 'auto'}

    with Ctx() as c:
        read = lambda: c.client.get(base, headers=c.panel).json()
        url = lambda key: f'{base}/{key}.glb'
        save = lambda add, remove=[]: c.client.put(base, headers=c.mum,
            json={'version': 1, 'add': add, 'remove': remove})
        assert read() == {'version': 1, 'looks': {}}
        assert c.client.get(url(keys[0]), headers=c.panel).status_code == 404
        for headers in (c.panel, c.kid):
            assert c.client.put(base, json={'version': 1, 'add': {}, 'remove': []}, headers=headers).status_code == 403
            assert c.client.put(url(keys[0]), content=glb, headers=headers).status_code == 403
        for key, data in [('bad', glb), (keys[0], b'bad!' + glb[4:]), (keys[0], glb + b'x')]:
            assert c.client.put(url(key), content=data, headers=c.mum).status_code == 400
        for key in keys:
            assert c.client.put(url(key), content=glb, headers=c.mum).status_code == 200
        missing = 'f' * 32
        assert save({keys[0]: row, missing: row}).json() == {
            'version': 1, 'looks': {keys[0]: row}, 'missing': [missing]}
        assert save({keys[1]: row}).json()['looks'] == {keys[0]: row, keys[1]: row}
        assert save({keys[1]: row}, [keys[1]]).status_code == 400
        assert save({}, [keys[0]]).json()['looks'] == {keys[1]: row}
        assert save({keys[1]: {**row, 'original_draws': 3}}).status_code == 200
        assert glb_path(keys[0]).exists(), 'metadata edit keeps the previous list'
        assert glb_path(keys[2]).exists(), 'another desk may still be listing its upload'
        old = time.time() - 3601
        os.utime(glb_path(keys[0]), (old, old))
        os.utime(glb_path(keys[2]), (old, old))
        response = c.client.get(url(keys[1]), headers=c.panel)
        assert response.content == glb and 'immutable' in response.headers['cache-control']
        glb_path(keys[1]).write_bytes(glb + b'x')
        assert read()['looks'] == {} and twin_looks.stored_keys() == []
        glb_path(keys[1]).unlink()
        assert read()['looks'] == {}
        glb_path(keys[1]).write_bytes(glb)
        assert twin_looks.stored_keys() == [keys[1]]
        for damaged in ('{', '{"version":1,"looks":[]}', '{"version":1,"looks":{"bad":{}}}'):
            (twin_looks.root() / 'looks.json').write_text(damaged, encoding='utf-8')
            with TestCase().assertLogs(twin_looks.__name__, logging.WARNING) as logged:
                assert read()['looks'] == {}
                assert read()['looks'] == {}
            assert len(logged.records) == 1
            assert save({keys[1]: row}).json()['looks'] == {keys[1]: row}
            assert glb_path(keys[0]).exists() and glb_path(keys[2]).exists()
        assert save({}, [keys[1]]).json()['looks'] == {}
        assert glb_path(keys[1]).exists()
        assert not glb_path(keys[0]).exists() and not glb_path(keys[2]).exists()
        path = twin_looks.root() / 'looks.json'
        path.write_text('{', encoding='utf-8')
        original = path.stat()
        with TestCase().assertLogs(twin_looks.__name__, logging.WARNING) as logged:
            read()
            path.write_text('{}', encoding='utf-8')
            os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
            read()
            path.write_text('{"version":1,"looks":{}}', encoding='utf-8')
            read()
            path.write_text('{', encoding='utf-8')
            os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
            read()
        assert len(logged.records) == 3


def test_revision_tracks_usable_files_and_updates_notify():
    with Ctx() as c:
        revision = '/api/house/twin/revision'
        def read():
            return c.client.get(revision, headers=c.panel).json()

        before = read()
        events = []
        remove = twin_store.add_change_listener(lambda: events.append('twin'))
        try:
            key = 'a' * 32
            glb = struct.pack('<4sII', b'glTF', 2, 12)
            assert c.client.put(f'/api/house/looks/{key}.glb', content=glb, headers=c.mum).status_code == 200
            assert read() == before and events == []
            body = {'version': 1, 'remove': [], 'add': {key: {'asset': 'import-table', 'bytes': 12,
                    'width': 16, 'height': 16, 'triangles': 8, 'draws': 1, 'density': 'auto'}}}
            assert c.client.put('/api/house/looks', json=body, headers=c.mum).status_code == 200
            after = read()
            assert after['looks'] != before['looks']
            assert {**after, 'looks': before['looks']} == before
            assert events == ['twin']
            body['add'][key]['width'] = 32
            assert c.client.put('/api/house/looks', json=body, headers=c.mum).status_code == 200
            assert read() == after and events == ['twin', 'twin']
            file = twin_looks.root() / f'{key}.glb'
            file.unlink()
            assert read() == before
            file.write_bytes(glb)
            assert read() == after
        finally:
            remove()


if __name__ == '__main__':
    test_store()
    test_revision_tracks_usable_files_and_updates_notify()
    print('Looks store passed.')
