"""Atomic cooked publication, retention, and authenticated disk downloads."""
from pathlib import Path
import os
from unittest.mock import patch
from test_twin_publish import seed, ts
from test_twin_bakes import Ctx
from test_twin_bake_runner_auth import mint
from test_twin_baked_store import png, body as baked_body
from services import twin_baked as baked, twin_cooked as store
from services.twin_cooked_format import file_id, cook_key


def packed(round_id, light, data):
    id = file_id(data)
    body = {'version': 2, 'key': '', 'baked': light, 'round': round_id,
            'scene': id, 'files': [{'id': id, 'bytes': len(data), 'gzip': False, 'unpacked': len(data)}]}
    body['key'] = cook_key(body)
    return body


def main():
    with Ctx() as c:
        seed()
        round_id = ts.published_id()
        abandoned = store._root() / ('f' * 32)
        abandoned.mkdir(parents=True)
        (abandoned / 'unfinished').write_bytes(b'partial')
        os.utime(abandoned, (0, 0))
        cooks = []
        for i in range(4):
            light = f'{i:032x}'
            data = png()
            baked.save_layer(light, 'sky', data)
            baked.save_manifest(light, baked_body(light, data))
            body = packed(round_id, light, bytes([i + 1]))
            assert store.current() == (cooks[-1] if cooks else None)
            try:
                store.save_manifest(body['key'], body)
                raise AssertionError('missing file accepted')
            except ValueError:
                pass
            id = body['scene']
            for wrong in (b'', b'wrong'):
                try:
                    store.save_file(body['key'], id, wrong)
                    raise AssertionError('wrong hash accepted')
                except ValueError:
                    pass
            store.save_file(body['key'], id, bytes([i + 1]))
            store.save_file(body['key'], id, bytes([i + 1]))
            unlisted = store._root() / body['key'] / 'unused'
            unlisted.write_bytes(b'not in this cook')
            store.save_manifest(body['key'], body)
            assert not unlisted.exists() and not abandoned.exists()
            cooks.append(body)
            assert store.current() == body and store.status()['current']
            assert isinstance(store.read_file(body['key'], id), Path)
            if i:
                assert baked.manifest(cooks[-2]['baked']) is not None
        assert store.manifest(cooks[0]['key']) is None
        assert store.manifest(cooks[-2]['key']) == cooks[-2]
        old = cooks[-1]
        short = packed(round_id, old['baked'], b'longer file')
        store.save_file(short['key'], short['scene'], b'longer file')
        (store._root() / short['key'] / short['scene']).write_bytes(b'short')
        try:
            store.save_manifest(short['key'], short)
            raise AssertionError('short file accepted')
        except ValueError:
            pass
        assert store.current() == old
        with patch.object(ts, 'published_id', return_value=round_id + 1):
            try:
                store.save_manifest(old['key'], old)
                raise AssertionError('old round accepted')
            except ValueError:
                pass
        assert store.current() == old
        url = '/api/house/cooked'
        response = c.client.get(url, headers=c.panel)
        assert response.status_code == 200 and response.json() == old
        assert response.headers['cache-control'] == 'no-cache'
        assert c.client.get(url).status_code == 401
        file_url = url + '/' + old['key'] + '/files/' + old['scene']
        response = c.client.get(file_url, headers=c.panel)
        assert response.status_code == 200 and response.content == bytes([4])
        assert response.headers['cache-control'] == 'private, max-age=31536000, immutable'
        assert c.client.get(url + '-status', headers=c.panel).json()['current']
        assert c.client.put(file_url, headers=c.panel, content=bytes([4])).status_code == 403
        runner = {'X-Runner-Token': mint(c)}
        assert c.client.put(file_url, headers=runner, content=bytes([4])).status_code == 200
        assert c.client.get(url, headers=runner).status_code == 200
        assert c.client.put(file_url, headers=c.mum, content=bytes([4])).status_code == 200
        assert c.client.put(url + '/' + old['key'], headers=c.mum, json=old).status_code == 200
    print('PASS cooked atomic files, retention, light protection, and stale round fence')


if __name__ == '__main__':
    main()
