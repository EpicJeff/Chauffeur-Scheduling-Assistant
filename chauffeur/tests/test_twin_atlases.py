"""Real atlas routes, auth, byte limits and atomic storage in isolated data."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_twin_bakes import Ctx, check, key_of, manifest
from services import auth, twin_bakes, twin_store

URL = '/api/house/atlases/'


def test_routes():
    template = URL + '{key}'
    check(auth.resolve('GET', template) == auth.WALL_OR_SERVICE, 'GET tier')
    check(auth.resolve('HEAD', template) == auth.WALL_OR_SERVICE, 'HEAD tier')
    check(auth.resolve('PUT', template) == auth.PARENTS, 'PUT tier')
    with Ctx() as c:
        key, data = key_of(101), b'\x1f\x8b\x00opaque atlas\xff'
        check(c.client.get(URL + key, headers=c.panel).status_code == 404, 'unknown atlas')
        missing = c.client.head(URL + key, headers=c.panel)
        check(missing.status_code == 404 and not missing.content, 'unknown atlas HEAD')
        r = c.client.put(URL + key, content=data, headers=c.mum)
        check(r.status_code == 200, r.text)
        for who in (c.mum, c.kid, c.panel):
            r = c.client.get(URL + key, headers=who)
            check(r.status_code == 200 and r.content == data, 'exact bytes for every reader')
            check('content-encoding' not in r.headers, 'gzip stays inside the container')
            with patch.object(twin_bakes, 'read_atlas', side_effect=AssertionError('HEAD read the atlas')):
                head = c.client.head(URL + key, headers=who)
                check(head.status_code == 200 and not head.content, 'HEAD checks presence without reading data')
        for who in (c.kid, c.panel):
            check(c.client.put(URL + key, content=b'no', headers=who).status_code == 403, 'non-parent PUT')
        check(c.client.get(URL + key, headers=c.panel).content == data, 'refusals preserve bytes')
        for method in ('get', 'head', 'put'):
            for bad in ('bad', 'G' * 32, 'a' * 65, '0123456789abcde.'):
                r = getattr(c.client, method)(URL + bad, headers=c.mum)
                check(r.status_code == 400, (method, bad, r.status_code))
        check(c.client.get(URL + key).status_code == 401, 'anonymous GET')
        check(c.client.head(URL + key).status_code == 401, 'anonymous HEAD')
        check(c.client.put(URL + key, content=data).status_code == 401, 'anonymous PUT')
        cap = twin_bakes.MAX_ATLAS_BYTES
        check(cap == 64 * 1024 * 1024, '64 MiB bound')
        check(c.client.put(URL + key_of(102), content=b'x' * (cap + 1), headers=c.mum).status_code == 413, 'over cap')
        check(c.client.get(URL + key_of(102), headers=c.mum).status_code == 404, 'oversize stores nothing')
        with patch.object(twin_bakes, 'MAX_ATLAS_BYTES', 4):
            check(c.client.put(URL + key, content=b'1234', headers=c.mum).status_code == 200, 'inclusive limit')
            check(c.client.put(URL + key, content=iter([b'123', b'45']), headers=c.mum).status_code == 413, 'stream limit')
            check(c.client.get(URL + key, headers=c.mum).content == b'1234', 'oversize preserves previous')


def test_prune():
    root = Path(twin_store.DATA_DIR) / 'atlases'
    with Ctx() as c:
        # Refreshing an old key makes it newest; only the last N uploads survive.
        keys = [key_of(n) for n in (201, 202, 203, 201)]
        for i, key in enumerate(keys):
            check(c.client.put(URL + key, content=bytes([i]), headers=c.mum).status_code == 200, 'upload')
            os.utime(root / key, (2_000_000_000 + i, 2_000_000_000 + i))
        check({p.name for p in root.iterdir()} == set(keys[-twin_bakes.KEEP_ATLASES:]), 'last two keys')
        check(all(not p.name.startswith('.') for p in root.iterdir()), 'no atomic-write leftovers')
        # Both bake cleanup entry points also bound the atlas folder. Input keys
        # are independent from bake output keys and are not filtered by live_keys.
        for cleanup in (lambda: twin_bakes.prune([]),
                        lambda: twin_bakes.save_manifest(key_of(301), manifest(), 'atlas-test')):
            extra = key_of(204)
            (root / extra).write_bytes(b'old')
            os.utime(root / extra, (1, 1))
            cleanup()
            check({p.name for p in root.iterdir()} == set(keys[-2:]), 'bake cleanup bounds atlases')


def test_prune_keeps_baked_and_lamp_layouts():
    root = Path(twin_store.DATA_DIR) / 'atlases'
    with Ctx() as c:
        lamp = [key_of(n) for n in (201, 202, 203)]
        baked = [f'baked-{n:032x}' for n in (301, 302, 303)]
        for i, key in enumerate([*baked, *lamp]):
            assert c.client.put(URL + key, headers=c.mum, content=b'layout').status_code == 200
            os.utime(root / key, (2_000_000_000 + i, 2_000_000_000 + i))
        twin_bakes.prune([])
        assert c.client.get(URL + baked[-1], headers=c.panel).content == b'layout'
        assert c.client.get(URL + lamp[-1], headers=c.panel).content == b'layout'
        assert {p.name for p in root.iterdir()} == set(baked[-2:] + lamp[-2:])


if __name__ == '__main__':
    for test in (test_routes, test_prune, test_prune_keeps_baked_and_lamp_layouts):
        test()
        print('  ok ', test.__name__)
    print('3/3 passed')
