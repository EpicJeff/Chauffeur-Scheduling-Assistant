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
            handle, size = store.open_file(body['key'], id)
            with handle:
                assert len(handle.read()) == size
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
        assert response.headers['content-type'] == 'application/octet-stream'
        assert response.headers['content-length'] == '1'
        assert c.client.get(url + '/' + old['key'] + '/files/' + ('0' * 64), headers=c.panel).status_code == 404
        # Deeply nested JSON returns 400 instead of 500 (RecursionError).
        deep = ('[' * 1500) + (']' * 1500)
        assert c.client.put(url + '/' + old['key'], headers=c.mum, content=deep.encode()).status_code == 400

        # Open handle on oldest cook must not fail the 3rd save; partial cook is hidden and cleaned on next save.
        def save_fresh(idx, payload):
            light = f'{idx:032x}'
            data = png()
            baked.save_layer(light, 'sky', data)
            baked.save_manifest(light, baked_body(light, data))
            body = packed(round_id, light, payload)
            store.save_file(body['key'], body['scene'], payload)
            store.save_manifest(body['key'], body)
            return body

        c1 = save_fresh(10, b'cook-one-data')
        c2 = save_fresh(11, b'cook-two-data')
        c1_dir = store._root() / c1['key']
        c1_file = c1_dir / c1['scene']
        with c1_file.open('rb') as locked:
            c3 = save_fresh(12, b'cook-three-data')
            assert store.current() == c3
            assert not (c1_dir / 'cook.json').exists()
            assert store.manifest(c1['key']) is None
            assert c.client.get(url + '/' + c1['key'] + '/files/' + c1['scene'], headers=c.panel).status_code == 404
            assert locked.read() == b'cook-one-data'
        c4 = save_fresh(13, b'cook-four-data')
        assert store.current() == c4
        assert not c1_dir.exists(), 'next save must remove leftover folder'

        # If cook.json itself cannot be removed, leave the entire older folder untouched.
        c3_dir = store._root() / c3['key']
        c3_manifest = c3_dir / 'cook.json'
        real_unlink = Path.unlink
        def block_c3_manifest(self, *args, **kwargs):
            if self == c3_manifest:
                raise PermissionError('locked manifest')
            return real_unlink(self, *args, **kwargs)
        with patch.object(Path, 'unlink', block_c3_manifest):
            c5 = save_fresh(14, b'cook-five-data')
        assert store.current() == c5
        assert c3_manifest.exists() and (c3_dir / c3['scene']).exists()

        # open_file streams from an open handle and closes it on success, error, and client disconnect.
        import asyncio
        import main
        handle, size = store.open_file(c5['key'], c5['scene'])
        assert size == len(b'cook-five-data') and not handle.closed
        resp = main._OpenFileResponse(handle, size, 'application/octet-stream', {'Cache-Control': 'private, max-age=31536000, immutable'})
        sent = []
        async def ok_receive():
            await asyncio.sleep(10)
            return {'type': 'http.disconnect'}
        async def ok_send(msg):
            sent.append(msg)
        asyncio.run(resp({'type': 'http', 'method': 'GET'}, ok_receive, ok_send))
        assert handle.closed
        assert b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body') == b'cook-five-data'

        handle2, size2 = store.open_file(c5['key'], c5['scene'])
        resp2 = main._OpenFileResponse(handle2, size2, 'application/octet-stream', {})
        async def fail_send(msg):
            raise RuntimeError('connection broken')
        try:
            asyncio.run(resp2({'type': 'http', 'method': 'GET'}, ok_receive, fail_send))
        except RuntimeError:
            pass
        assert handle2.closed, 'handle must close on send error'

        handle3, size3 = store.open_file(c5['key'], c5['scene'])
        resp3 = main._OpenFileResponse(handle3, size3, 'application/octet-stream', {})
        async def disc_receive():
            return {'type': 'http.disconnect'}
        async def slow_send(msg):
            await asyncio.sleep(0.05)
        asyncio.run(resp3({'type': 'http', 'method': 'GET'}, disc_receive, slow_send))
        assert handle3.closed, 'handle must close on client disconnect'
    print('PASS cooked atomic files, retention, light protection, and stale round fence')


if __name__ == '__main__':
    main()
