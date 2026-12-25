import struct

from test_twin_bakes import Ctx
from services import twin_store


def test_store():
    base = '/api/house/looks'
    keys = [f'{i:032x}' for i in range(3)]
    glb = struct.pack('<4sII', b'glTF', 2, 12)

    def manifest(key):
        return {'version': 1, 'looks': {key: {'asset': 'import-table', 'bytes': len(glb),
                'width': 16, 'height': 16, 'triangles': 8, 'draws': 1, 'density': 'auto'}}}

    with Ctx() as c:
        assert c.client.get(base, headers=c.panel).json() == {'version': 1, 'looks': {}}
        url = lambda key: f'{base}/{key}.glb'
        assert c.client.get(url(keys[0]), headers=c.panel).status_code == 404
        for headers in (c.panel, c.kid):
            assert c.client.put(base, json=manifest(keys[0]), headers=headers).status_code == 403
            assert c.client.put(url(keys[0]), content=glb, headers=headers).status_code == 403
        for key, data in [('bad', glb), (keys[0], b'bad!' + glb[4:]), (keys[0], glb + b'x')]:
            assert c.client.put(url(key), content=data, headers=c.mum).status_code == 400
        missing = c.client.put(base, json=manifest(keys[0]), headers=c.mum)
        assert missing.status_code == 409 and '1' in missing.json()['detail']
        for key in keys:
            expected = manifest(key)
            if key == keys[-1]:
                expected['looks'][key]['original_draws'] = 3
            assert c.client.put(url(key), content=glb, headers=c.mum).status_code == 200
            assert c.client.put(base, json=expected, headers=c.mum).status_code == 200
            for headers in (c.mum, c.panel, c.kid):
                assert c.client.get(base, headers=headers).json() == expected
                response = c.client.get(url(key), headers=headers)
                assert response.content == glb and 'immutable' in response.headers['cache-control']
        assert c.client.get(url(keys[0]), headers=c.panel).status_code == 404
        assert c.client.get(url(keys[1]), headers=c.panel).content == glb


def test_revision_notifies_only_for_changed_keys():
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
            body = {'version': 1, 'looks': {key: {'asset': 'import-table', 'bytes': 12,
                    'width': 16, 'height': 16, 'triangles': 8, 'draws': 1, 'density': 'auto'}}}
            assert c.client.put('/api/house/looks', json=body, headers=c.mum).status_code == 200
            after = read()
            assert after['looks'] != before['looks']
            assert {**after, 'looks': before['looks']} == before
            assert events == ['twin']
            body['looks'][key]['width'] = 32
            assert c.client.put('/api/house/looks', json=body, headers=c.mum).status_code == 200
            assert read() == after and events == ['twin']
        finally:
            remove()


if __name__ == '__main__':
    test_store()
    test_revision_notifies_only_for_changed_keys()
    print('Looks store passed.')
