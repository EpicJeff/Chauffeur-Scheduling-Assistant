"""Bake storage and keys (Task 2 of docs/superpowers/plans/2026-11-10-house-baked-lights.md;
spec docs/superpowers/specs/2026-11-10-house-baked-lights-design.md, decisions 4 and 5).

Real FastAPI app, auth enforcement ON and the local service grace OFF
(storage.get_settings patched), a parent (mum), a child (kid) and an enrolled
wall panel. Routes under test:

- POST /api/house/bakes/{key}/{page}.png   PARENTS          raw PNG body
- GET  /api/house/bakes/{key}/{page}.png   WALL_OR_SERVICE  ETag, 304, 404
- POST /api/house/bakes/{key}/grid/{name}.bin PARENTS       raw MVG1 body
- GET  /api/house/bakes/{key}/grid/{name}.bin WALL_OR_SERVICE ETag, 304, 404
- GET  /api/house/bakes/{key}              WALL_OR_SERVICE  the manifest, 404 when none
- PUT  /api/house/bakes/{key}              PARENTS          the manifest (JSON body)
- services.twin_bakes.prune(live_keys)     removes every other key's bakes

Decisions pinned here where the plan leaves room:

- Where pages live: os.path.join(twin_store.DATA_DIR, 'bakes', key, f'{page}.png')
  (twin_store.DATA_DIR is the house's data folder, <data>/twin). The manifest
  is a .json file beside the pages; grid chunks are grid-<name>.bin beside it.
  No temp files remain after a write, even under concurrent writes.
- Key format: lowercase hex, 16 to 64 characters (^[0-9a-f]{16,64}$). A bad key
  is refused with 400 on every write; reads answer 400 or 404; nothing is ever
  written for it. Page: a non-negative decimal integer; anything else is
  refused (400, 404 or 422).
- Upload body: raw bytes (not multipart), Content-Type image/png. It must start
  with the PNG signature (else 400 or 415). Any PNG size is accepted (the 2048
  page size is the client's business). Over 16 MiB (16 * 1024 * 1024 bytes):
  413, nothing stored.
- Upload answer: 200 with JSON {'etag': <the same value the GET's ETag header
  then carries>}.
- GET: 200, Content-Type image/png, the exact bytes, an ETag header; a matching
  If-None-Match answers 304; new bytes give a new ETag. A missing page is 404.
- Manifest: {'pages': int >= 1, 'lights': {device: {'page', 'channel', 'key'}}}. channel 0..3; page 0..pages-1; a light's key has
  the key format. A bad manifest is 400 and nothing is stored. GET answers the
  stored pages and lights unchanged; legacy sky metadata is ignored.
- Concurrency (Review Focus 2): while two parents upload different bytes to the
  same page and a panel reads it, every read is exactly one of the uploads (never
  a mix, never truncated, never an error) and every upload answers 200. The
  last write wins. On Windows a replace onto a file a reader holds open fails,
  so a read must not hold the file open across a replace (or the replace must
  wait and retry); on Linux the rename is atomic by itself.

The every-route-has-a-rule check lives in tests/test_auth.py; this file pins
the bake rules' tiers directly.

Run from chauffeur/:  env -u HA_BASE_URL python tests/test_twin_bakes.py
"""
import io
import os
import re
import sys
import tempfile
import threading
import traceback
from unittest.mock import patch

if not os.environ.get('CHAUFFEUR_DATA_DIR', '').startswith(tempfile.gettempdir()):
    os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_twin_bakes_')
os.environ.pop('HA_BASE_URL', None)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

from services import auth, storage  # noqa: E402
from services import twin_store  # noqa: E402

_real_settings = storage.get_settings

PAGE_TEMPLATE = '/api/house/bakes/{key}/{page}.png'
GRID_TEMPLATE = '/api/house/bakes/{key}/grid/{name}.bin'
MANIFEST_TEMPLATE = '/api/house/bakes/{key}'
CAP = 16 * 1024 * 1024
GRID_CAP = 8 * 1024 * 1024
GRID_SIG = b'MVG1'
PNG_SIG = b'\x89PNG\r\n\x1a\n'
STORED = re.compile(r'^(\d+\.png|[^.][^/]*\.json)$')


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def page_url(key, page):
    return f'/api/house/bakes/{key}/{page}.png'


def manifest_url(key):
    return f'/api/house/bakes/{key}'


def grid_url(key, name):
    return f'/api/house/bakes/{key}/grid/{name}.bin'


def key_of(n):
    return f'{n:040x}'


def png(size=8, seed=0, noise=False):
    """A real RGBA PNG; noise=True makes it incompressible (big)."""
    if noise:
        data = os.urandom(size * size * 4)
    else:
        data = bytes((seed + i) % 256 for i in range(size * size * 4))
    out = io.BytesIO()
    Image.frombytes('RGBA', (size, size), data).save(out, format='PNG')
    return out.getvalue()


def bakes_dir():
    return os.path.join(twin_store.DATA_DIR, 'bakes')


def stored_path(key, page):
    return os.path.join(bakes_dir(), key, f'{page}.png')


def manifest(pages=2):
    return {'pages': pages,
            'lights': {'dev-k-light': {'page': 0, 'channel': 0, 'key': key_of(0xa1)},
                       'dev-k-lamp': {'page': 0, 'channel': 3, 'key': key_of(0xa2)},
                       'dev-hall': {'page': pages - 1, 'channel': 1, 'key': key_of(0xa3)}},
            'sky': {'page': pages - 1, 'channel': 2}}


class Ctx:
    """People, a panel and the client, auth enforced; enter with `with Ctx() as c`."""

    def __enter__(self):
        from fastapi.testclient import TestClient
        import main
        for mid, role in (('mum', 'parent'), ('kid', 'child')):
            if not storage.get_member(mid):
                storage.add_member({'id': mid, 'name': mid.title(), 'role': role, 'status': 'active'})
        self.mum = {'X-Member-Token': storage.create_member_token('mum', proof='password', minted_on='personal')}
        self.kid = {'X-Member-Token': storage.create_member_token('kid', proof='pin', minted_on='personal')}
        self.panel = {'X-Device-Token': storage.enrol_device_token('panel-1', 'Kitchen panel', by_member='mum')}
        # Local grace off: a caller with no proof is nobody (401), not Argyle on the LAN.
        self.patch = patch.object(storage, 'get_settings', side_effect=lambda: {
            **_real_settings(), 'auth_enforce': True, 'service_local_grace': False})
        self.patch.start()
        self.client = TestClient(main.app)
        return self

    def __exit__(self, *exc):
        self.patch.stop()

    def upload(self, key, page, body, who=None, content_type='image/png', owner='test-desk'):
        return self.client.post(page_url(key, page), content=body,
                                headers={**(self.mum if who is None else who), 'Content-Type': content_type,
                                         'X-Bake-Owner': owner})

    def put_manifest(self, key, body, who=None, owner='test-desk'):
        return self.client.put(manifest_url(key), json=body,
                               headers={**(self.mum if who is None else who), 'X-Bake-Owner': owner})

    def upload_grid(self, key, name, body, who=None, owner='test-desk'):
        return self.client.post(grid_url(key, name), content=body,
                                headers={**(self.mum if who is None else who),
                                         'Content-Type': 'application/octet-stream', 'X-Bake-Owner': owner})


# ---------------------------------------------------------------- tests

def test_editor_manifest_follows_undo_and_prefers_incomplete_matches():
    import json
    from pathlib import Path

    first, moved, undo = 41, 42, 43
    history = {first: 'original', moved: 'edited', undo: 'original'}
    original_key, moved_key, retry_key = (key_of(n) for n in range(1, 4))
    current = first

    with tempfile.TemporaryDirectory() as directory, Ctx() as c, \
         patch.object(twin_store, 'DATA_DIR', directory), \
         patch.object(twin_store, 'rounds', side_effect=lambda: [
             {'id': round_id, **({'lighting': lighting} if lighting is not None else {})}
             for round_id, lighting in history.items()]), \
         patch.object(twin_store, 'round_lighting', side_effect=history.get), \
         patch.object(twin_store, 'current_id', side_effect=lambda: current):
        def save(key, round_id, complete, mtime):
            path = Path(directory) / 'bakes' / key / 'manifest.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({**manifest(), 'round': round_id, 'complete': complete}), encoding='utf-8')
            os.utime(path, (mtime, mtime))

        def editor_bake():
            response = c.client.get('/api/house/bakes', headers=c.mum)
            assert response.status_code == 200, response.text
            return response.json()

        save(original_key, first, True, 100)
        current = moved
        assert editor_bake()['key'] == original_key, 'no match falls back to the newest bake'
        save(moved_key, moved, True, 300)
        assert editor_bake()['key'] == moved_key
        current = undo
        assert editor_bake()['key'] == original_key, 'undo returns the original bake'
        save(retry_key, undo, False, 200)
        retry = editor_bake()
        assert retry['key'] == retry_key and retry['manifest']['complete'] is False
        save(retry_key, undo, False, 50)
        assert editor_bake()['key'] == original_key, 'choose the newest matching bake'
        save(retry_key, undo, False, 100)
        assert editor_bake()['key'] == original_key, 'complete wins a timestamp tie'
        save(retry_key, undo, True, 100)
        assert editor_bake()['key'] == retry_key, 'higher round wins between complete matches'
        history[first] = history[undo] = None
        assert editor_bake()['key'] == moved_key, 'absent lighting supplies no evidence of a match'


def test_latest_manifest_is_parent_only_metadata_and_signatures_stay_bounded():
    from pathlib import Path
    key = key_of(0xf333)
    body = manifest()
    body.update(round=43, complete=True)
    for entry in body['lights'].values():
        entry['cheap'] = 'a' * 32
    with Ctx() as c:
        check(auth.resolve('GET', '/api/house/bakes') == auth.PARENTS, 'latest metadata has its own parent rule')
        check(c.put_manifest(key, body).status_code == 200, 'publish signed entries')
        original = Path.read_bytes
        def metadata_only(path):
            check(path.name == 'manifest.json', 'latest lookup never reads page or atlas bytes')
            return original(path)
        with patch.object(Path, 'read_bytes', metadata_only):
            r = c.client.get('/api/house/bakes', headers=c.mum)
        check(r.status_code == 200 and r.json() == {'key': key, 'manifest': body}, r.text)
        for who in (c.kid, c.panel, {}):
            check(c.client.get('/api/house/bakes', headers=who).status_code in (401, 403), 'metadata stays parent-only')
        for bad in ('x' * 32, '', 1, ['a' * 32]):
            body['lights']['dev-k-light']['cheap'] = bad
            check(c.put_manifest(key, body).status_code == 400, 'invalid signature rejected')
        body['lights']['dev-k-light']['cheap'] = 'b' * 32
        body['padding'] = 'x' * (1024 * 1024)
        check(c.put_manifest(key, body).status_code == 400, 'the 1 MiB cap is unchanged')

def test_viewer_proof_fields_round_trip_and_reject_invalid_values():
    key = key_of(0xabc)
    body = manifest()
    proof = {'materials': {'finish': 'a' * 16, 'unlisted': 'missing'}, 'mirrors': 'b' * 16}
    roles = {'rules': 'd' * 16, 'roles': {'roof': 'e' * 16, 'siding': 'missing'}}
    body.update(receiverMaterials=proof, lampRules='c' * 16, lampKitRoles=roles)
    with Ctx() as c:
        response = c.put_manifest(key, body)
        check(response.status_code == 200, response.text)
        check(c.client.get(manifest_url(key), headers=c.mum).json() == body, 'proofs round trip')
        for bad in (None, [], {}, {**proof, 'mirrors': 1}, {**proof, 'materials': {'finish': ''}},
                    {**proof, 'materials': {'x' * 257: 'missing'}},
                    {**proof, 'materials': {str(i): 'missing' for i in range(4097)}}):
            check(c.put_manifest(key, {**body, 'receiverMaterials': bad}).status_code == 400, 'invalid receiver proof')
        check(c.put_manifest(key, {**body, 'lampRules': []}).status_code == 400, 'invalid lamp rules')
        for bad in (None, [], {}, {**roles, 'rules': 1}, {**roles, 'roles': {'roof': ''}},
                    {**roles, 'roles': {'x' * 257: 'missing'}}):
            check(c.put_manifest(key, {**body, 'lampKitRoles': bad}).status_code == 400, 'invalid kit role proof')


def test_force_round_tokens_round_trip_and_reject_invalid_values():
    key = key_of(0xbac)
    body = manifest()
    body['forceRound'] = 'desk.123-force'
    body['complete'] = False
    body['lights']['dev-k-light']['forceRound'] = 'desk.123-force'
    with Ctx() as c:
        r = c.put_manifest(key, body)
        check(r.status_code == 200, r.text)
        check(c.client.get(manifest_url(key), headers=c.mum).json() == body, 'force fields round trip')
        for target in (body, body['lights']['dev-k-light']):
            before = target['forceRound']
            for invalid in (None, 1, True, '', 'x' * 65, '../escape', []):
                target['forceRound'] = invalid
                check(c.put_manifest(key, body).status_code == 400, f'invalid force token {invalid!r}')
            target['forceRound'] = before
        check(c.put_manifest(key, {**body, 'padding': 'x' * (1024 * 1024)}).status_code == 400, 'byte cap retained')
        check(c.client.get(manifest_url(key), headers=c.mum).json() == body, 'rejected writes preserve saved force')
        check(c.put_manifest(key, body, who=c.kid).status_code == 403, 'force write stays parents only')


def test_routes_have_their_tiers():
    for method, template, tier in (('POST', PAGE_TEMPLATE, auth.PARENTS), ('GET', PAGE_TEMPLATE, auth.WALL_OR_SERVICE),
                                   ('GET', MANIFEST_TEMPLATE, auth.WALL_OR_SERVICE), ('PUT', MANIFEST_TEMPLATE, auth.PARENTS)):
        check(auth.resolve(method, template) == tier, f'{method} {template}: {auth.resolve(method, template)}')
    import main
    served = {(m, r.path) for r in main.app.routes for m in (getattr(r, 'methods', None) or ())}
    for method, template in (('POST', PAGE_TEMPLATE), ('GET', PAGE_TEMPLATE), ('GET', MANIFEST_TEMPLATE), ('PUT', MANIFEST_TEMPLATE)):
        check((method, template) in served, f'the app serves {method} {template}')


def test_raw_lamp_records():
    from pathlib import Path
    from services import access_readers, twin_bakes

    key, name = key_of(0x451), 'a' * 32
    url = f'{manifest_url(key)}/raw/{name}.bin'
    template = f'{MANIFEST_TEMPLATE}/raw/{{name}}.bin'
    for method in ('GET', 'POST'):
        assert auth.resolve(method, template) == auth.PARENTS
        assert access_readers.resolve_route(method, template)[1:3] == ('NONE', ())
    with Ctx() as c:
        headers = {**c.mum, 'X-Bake-Owner': 'test-desk'}
        assert c.client.get(url, headers=c.mum).status_code == 404
        assert c.client.get(url.replace(name, 'invalid'), headers=c.mum).status_code == 400
        assert c.client.post(url.replace(name, 'invalid'), content=b'RLS1', headers=headers).status_code == 400
        assert c.client.post(url, content=b'bad!', headers=headers).status_code == 400
        assert c.client.post(url, content=b'RLS1' + bytes(CAP), headers=headers).status_code == 413
        assert c.client.post(url, content=b'RLS1first', headers=headers).status_code == 200
        assert c.client.post(url, content=b'RLS1other', headers={**headers, 'X-Bake-Owner': 'other'}).status_code == 409
        assert c.client.post(url, content=b'RLS1second', headers=headers).status_code == 200
        assert c.client.get(url, headers=c.mum).content == b'RLS1second'
        assert c.client.get(url, headers=c.panel).status_code == 403
        assert c.client.get(url, headers=c.kid).status_code == 403
        assert c.client.get(url).status_code == 401
        raw = Path(bakes_dir()) / key / 'raw'
        assert (raw / f'{name}.bin').read_bytes() == b'RLS1second'
        assert c.put_manifest(key, {**manifest(), 'complete': False}).status_code == 200
        with patch.object(twin_bakes.shutil, 'rmtree', side_effect=OSError('busy')):
            assert c.put_manifest(key, {**manifest(), 'complete': True}).status_code == 200
        assert c.put_manifest(key, {**manifest(), 'complete': True}).status_code == 200
        assert not raw.exists()


def test_raw_write_keeps_an_active_key_during_pruning():
    from pathlib import Path
    from services import twin_bakes

    key = key_of(0x452)
    with Ctx() as c:
        url = f'{manifest_url(key)}/raw/{"b" * 32}.bin'
        headers = {**c.mum, 'X-Bake-Owner': 'test-desk'}
        assert c.client.post(url, content=b'RLS1first', headers=headers).status_code == 200
        folder = Path(bakes_dir()) / key
        raw = folder / 'raw'
        old = twin_bakes._now() - 3600
        os.utime(folder, (old, old))
        os.utime(raw, (old, old))
        assert twin_bakes._touched(folder) > old
        for n in (0x453, 0x454):
            assert c.put_manifest(key_of(n), manifest()).status_code == 200
        assert c.client.get(url, headers=c.mum).content == b'RLS1first'


def test_grid_routes_have_their_tiers():
    import main
    from services import access_readers
    served = {(m, r.path) for r in main.app.routes for m in (getattr(r, 'methods', None) or ())}
    for method, tier in (('POST', auth.PARENTS), ('GET', auth.WALL_OR_SERVICE)):
        check(auth.resolve(method, GRID_TEMPLATE) == tier, f'{method} grid tier')
        check((method, GRID_TEMPLATE) in served, f'app serves {method} grid')
        row = access_readers.resolve_route(method, GRID_TEMPLATE)
        check(row is not None and row[1:3] == ('NONE', ()), 'grid transport reads no piece words')


def test_grid_roundtrip():
    from pathlib import Path
    from services import twin_bakes
    key, name, other = key_of(0x301), 'a' * 16, 'b' * 64
    first, second = GRID_SIG + bytes(range(256)), GRID_SIG + b'new chunk'
    with Ctx() as c:
        check(c.client.get(grid_url(key, name), headers=c.panel).status_code == 404, 'missing grid is 404')
        saved = c.upload_grid(key, name, first)
        check(saved.status_code == 200, saved.text)
        info = saved.json()
        check(set(info) == {'etag', 'version'}, info)
        check(len(info['version']) == 3 and all(isinstance(n, str) and n.isdecimal() for n in info['version']),
              'stat identity stays exact through JavaScript JSON')
        path = Path(bakes_dir()) / key / f'grid-{name}.bin'
        check(path.read_bytes() == first, 'grid lives next to pages, byte for byte')
        for who in (c.mum, c.kid, c.panel):
            got = c.client.get(grid_url(key, name), headers=who)
            check(got.status_code == 200 and got.content == first, 'authenticated grid read')
            check(got.headers['content-type'].startswith('application/octet-stream'), got.headers)
            check(got.headers['etag'] == info['etag'], got.headers)
            check(got.headers['X-Bake-Digest'] == info['etag'] and int(got.headers['X-Bake-Size']) == len(first),
                  'grid integrity headers mirror pages')
            for match in (info['etag'], 'W/' + info['etag'], '*', '"old", ' + info['etag']):
                same = c.client.get(grid_url(key, name), headers={**who, 'If-None-Match': match})
                check(same.status_code == 304 and not same.content and same.headers['etag'] == info['etag'],
                      'matching grid has no response body')
        check(twin_bakes.grid_response(key, name) == (first, info['etag'], len(first)), 'service read contract')
        check(twin_bakes.grid_response(key, name, [info['etag']]) == (None, info['etag'], len(first)),
              'service conditional contract')
        direct = twin_bakes.save_grid(key, other, first, 'test-desk')
        check(set(direct) == {'etag', 'version'}, 'service write contract')
        changed = c.upload_grid(key, name, second)
        check(changed.status_code == 200, changed.text)
        fresh = c.client.get(grid_url(key, name), headers={**c.panel, 'If-None-Match': info['etag']})
        check(fresh.status_code == 200 and fresh.content == second, 'old ETag fetches replacement')
        check(fresh.headers['etag'] == changed.json()['etag'] != info['etag'], 'new bytes have a new ETag')
        check(c.client.get(grid_url(key, other), headers=c.panel).content == first, 'chunks are independent')
        check(sorted(p.name for p in path.parent.iterdir()) == [f'grid-{name}.bin', f'grid-{other}.bin'],
              'no temporary files remain')


def test_grid_rejects_bad_signature():
    from services import twin_bakes
    key, name = key_of(0x302), 'a' * 32
    check(twin_bakes.GRID_SIGNATURE == GRID_SIG, 'MVG1 signature')
    with Ctx() as c:
        for body in (b'', b'MVG', b'MVG2bad', PNG_SIG + b'png', b'prefixMVG1'):
            check(c.upload_grid(key, name, body).status_code == 400, 'bad signature is 400')
            try:
                twin_bakes.save_grid(key, name, body, 'test-desk')
            except ValueError:
                pass
            else:
                raise AssertionError('service must also reject bad signatures')
        check(not os.path.exists(os.path.join(bakes_dir(), key)), 'no bad grid stored')


def test_grid_rejects_oversize():
    from services import twin_bakes
    key, name = key_of(0x303), 'a' * 32
    check(twin_bakes.MAX_GRID_BYTES == GRID_CAP, 'grid cap is exactly 8 MiB')
    body = GRID_SIG + b'\0' * (GRID_CAP - len(GRID_SIG))
    with Ctx() as c:
        check(c.upload_grid(key, name, body).status_code == 200, 'exact cap accepted')
        with patch.object(twin_bakes, 'save_grid', side_effect=AssertionError('stream cap must precede storage')):
            check(c.upload_grid(key, name, body + b'!').status_code == 413, 'over cap rejected while streaming')
        try:
            twin_bakes.save_grid(key, name, body + b'!', 'test-desk')
        except ValueError:
            pass
        else:
            raise AssertionError('service cap cannot be bypassed')
        check(c.client.get(grid_url(key, name), headers=c.panel).content == body, 'refused replacement preserves bytes')


def test_grid_accepts_gzipped_mvg1_and_validates_it():
    import gzip
    from services import twin_bakes
    key, name = key_of(0x30A), 'c' * 32
    check(twin_bakes.MAX_GRID_EXPANDED_BYTES == 64 * 1024 * 1024, 'expanded cap is 64 MiB')
    real = gzip.compress(GRID_SIG + bytes(range(256)) * 40)
    check(real[:2] == b'\x1f\x8b', 'fixture is gzip')
    with Ctx() as c:
        saved = c.upload_grid(key, name, real)
        check(saved.status_code == 200, saved.text)
        got = c.client.get(grid_url(key, name), headers=c.panel)
        check(got.status_code == 200 and got.content == real, 'gzip stored and served byte-identical')
        bad = {
            'inner bytes not MVG1': gzip.compress(b'PNG!' + b'x' * 64),
            'empty gzip': gzip.compress(b''),
            'truncated gzip': real[:len(real) // 2],
            'corrupt gzip': real[:10] + bytes(b ^ 0xFF for b in real[10:40]) + real[40:],
            'bomb over 64 MiB': gzip.compress(GRID_SIG + b'\0' * (64 * 1024 * 1024), compresslevel=9),
        }
        check(len(bad['bomb over 64 MiB']) < twin_bakes.MAX_GRID_BYTES, 'bomb fixture fits the wire cap')
        for label, body in bad.items():
            other = 'd' * 32
            check(c.upload_grid(key, other, body).status_code == 400, f'{label} is 400')
            try:
                twin_bakes.save_grid(key, other, body, 'test-desk')
            except ValueError:
                pass
            else:
                raise AssertionError(f'service must reject {label}')
        check(c.client.get(grid_url(key, 'd' * 32), headers=c.panel).status_code == 404, 'no bad gzip stored')
        okay = gzip.compress(GRID_SIG + b'\0' * (64 * 1024 * 1024 - len(GRID_SIG)), compresslevel=9)
        check(c.upload_grid(key, 'e' * 32, okay).status_code == 200, 'exactly 64 MiB expanded is accepted')


def test_grid_names_and_keys_are_checked():
    from services import twin_bakes
    key, name = key_of(0x304), 'a' * 32
    with Ctx() as c:
        for bad in ('a' * 15, 'a' * 65, 'A' * 32, 'g' * 32, 'a' * 16 + '_', 'a' * 16 + '.'):
            for k, n in ((bad, name), (key, bad)):
                check(c.upload_grid(k, n, GRID_SIG).status_code == 400, 'bad key or name write is 400')
                check(c.client.get(grid_url(k, n), headers=c.panel).status_code == 400, 'bad key or name read is 400')
        for bad in ('../escape', '', None, 123, ['a' * 32]):
            try:
                twin_bakes.save_grid(key, bad, GRID_SIG, 'test-desk')
            except ValueError:
                pass
            else:
                raise AssertionError(f'invalid grid name accepted: {bad!r}')
        check(not os.path.exists(os.path.join(bakes_dir(), key)), 'bad names create no directory')


def test_grid_auth_and_shared_lease():
    from services import twin_bakes
    key, name, first = key_of(0x305), 'a' * 32, GRID_SIG + b'first'
    clock = [1000.0]
    with Ctx() as c, patch.object(twin_bakes, '_now', side_effect=lambda: clock[0]):
        for who, status in ((c.kid, 403), (c.panel, 403), ({}, 401)):
            check(c.upload_grid(key, name, first, who=who).status_code == status, 'grid writes are parents only')
        check(c.client.get(grid_url(key, name)).status_code == 401, 'anonymous grid read refused')
        check(c.client.post(grid_url(key, name), content=first, headers=c.mum).status_code == 400, 'owner required')
        check(c.upload(key, 0, png(), owner='desk-a').status_code == 200, 'page takes key lease')
        check(c.upload_grid(key, name, first, owner='desk-b').status_code == 409, 'page lease fences grids')
        check(c.upload_grid(key, name, first, owner='desk-a').status_code == 200, 'own live grid write')
        clock[0] += 61
        check(c.upload_grid(key, name, first, owner='desk-b').status_code == 200, 'expired unclaimed grid write renews')
        check(twin_bakes._LEASES[key] == ('desk-b', 1121.0), 'grid renews same key lease')
        check(c.upload(key, 0, png(seed=2), owner='desk-a').status_code == 409, 'grid lease fences pages')
        check(c.put_manifest(key, manifest(), owner='desk-a').status_code == 409, 'grid lease fences manifest')
        check(c.upload_grid(key, name, GRID_SIG + b'changed', owner='desk-a').status_code == 409, 'stale grid fenced')
        check(c.client.get(grid_url(key, name), headers=c.panel).content == first, 'conflict preserves grid')


def test_grid_atomic_failure_preserves_previous_chunk():
    from pathlib import Path
    from services import twin_bakes
    key, name, first = key_of(0x306), 'a' * 32, GRID_SIG + b'first'
    saved = twin_bakes.save_grid(key, name, first, 'test-desk')
    with patch.object(twin_bakes.os, 'replace', side_effect=OSError('replacement failed')):
        try:
            twin_bakes.save_grid(key, name, GRID_SIG + b'second', 'test-desk')
        except OSError:
            pass
        else:
            raise AssertionError('injected replace failure must run')
    check(twin_bakes.grid_response(key, name) == (first, saved['etag'], len(first)), 'failed write preserves bytes and tag')
    check([p.name for p in (Path(bakes_dir()) / key).iterdir()] == [f'grid-{name}.bin'], 'failed write cleans temp file')


def test_grid_pruned_with_key():
    from services import twin_bakes
    keys, name, body = [key_of(0x310 + i) for i in range(3)], 'a' * 32, GRID_SIG + b'grid'
    twin_bakes.prune(set())
    with Ctx() as c:
        for key in keys:
            check(c.upload_grid(key, name, body).status_code == 200, 'seed chunk')
            check(c.put_manifest(key, manifest()).status_code == 200, 'publish key')
            _age(key, 3600)
        check(c.client.get(grid_url(keys[0], name), headers=c.panel).status_code == 404, 'older-key prune removes grid')
        twin_bakes.prune({keys[1]})
        check(c.client.get(grid_url(keys[2], name), headers=c.panel).status_code == 404, 'explicit prune removes grid')
        check(c.client.get(grid_url(keys[1], name), headers=c.panel).content == body, 'live key retains grid')
        twin_bakes.prune(set())
        check(not os.path.exists(os.path.join(bakes_dir(), keys[1])), 'empty live keys removes grid folder')


def test_manifest_accepts_grid_fields():
    import copy
    key, body = key_of(0x320), manifest()
    body['lights']['dev-k-light'].update(grid='a' * 16, gridLayout='b' * 64)
    body['lights']['dev-k-lamp'].update(grid='c' * 64, gridLayout='d' * 16)
    with Ctx() as c:
        check(c.put_manifest(key, body).status_code == 200, 'grid fields accepted beside legacy entries')
        check(c.client.get(manifest_url(key), headers=c.panel).json() == body, 'grid metadata round trips unchanged')
        for field in ('grid', 'gridLayout'):
            for value in (None, True, 123, [], '', 'a' * 15, 'a' * 65, 'A' * 32, '../escape', 'g' * 32):
                bad = copy.deepcopy(body)
                bad['lights']['dev-k-light'][field] = value
                check(c.put_manifest(key, bad).status_code == 400, f'invalid {field}: {value!r}')
        check(c.client.get(manifest_url(key), headers=c.panel).json() == body, 'invalid fields preserve publication')
        check(c.put_manifest(key, {**body, 'padding': 'x' * (1024 * 1024)}).status_code == 400, 'manifest cap unchanged')


def test_upload_then_download_with_etag():
    key, first, second = key_of(1), png(seed=1), png(seed=2)
    with Ctx() as c:
        r = c.upload(key, 0, first)
        check(r.status_code == 200, (r.status_code, r.text))
        etag = r.json().get('etag')
        check(isinstance(etag, str) and etag, f'the upload answers its etag: {r.text}')
        with open(stored_path(key, 0), 'rb') as f:
            check(f.read() == first, 'the page is stored at DATA_DIR/bakes/<key>/0.png, byte for byte')

        got = c.client.get(page_url(key, 0), headers=c.mum)
        check(got.status_code == 200 and got.content == first, (got.status_code, len(got.content)))
        check(got.headers.get('content-type', '').startswith('image/png'), got.headers.get('content-type'))
        check(got.headers.get('etag') == etag, ('the GET carries the upload\'s etag', got.headers.get('etag'), etag))

        same = c.client.get(page_url(key, 0), headers={**c.mum, 'If-None-Match': etag})
        check(same.status_code == 304 and not same.content, ('unchanged page: 304, no body', same.status_code, len(same.content)))

        r = c.upload(key, 0, second)
        check(r.status_code == 200, (r.status_code, r.text))
        fresh = c.client.get(page_url(key, 0), headers={**c.mum, 'If-None-Match': etag})
        check(fresh.status_code == 200 and fresh.content == second, ('new bytes after a rewrite', fresh.status_code))
        check(fresh.headers.get('etag') not in (None, etag) and fresh.headers.get('etag') == r.json().get('etag'),
              ('new bytes, new etag', etag, fresh.headers.get('etag'), r.text))

        # Pages are independent; a page never written is 404.
        r = c.upload(key, 1, first)
        check(r.status_code == 200, r.text)
        check(c.client.get(page_url(key, 1), headers=c.mum).content == first, 'page 1 holds its own bytes')
        check(c.client.get(page_url(key, 0), headers=c.mum).content == second, 'page 0 untouched by page 1')
        check(c.client.get(page_url(key, 7), headers=c.mum).status_code == 404, 'a page never written is 404')
        check(c.client.get(page_url(key_of(99), 0), headers=c.mum).status_code == 404, 'an unknown key is 404')
        left = sorted(os.listdir(os.path.join(bakes_dir(), key)))
        check(all(STORED.match(n) for n in left), f'nothing but pages (and a manifest) in the key folder: {left}')


def test_manifest_round_trip_and_checks():
    key = key_of(2)
    with Ctx() as c:
        check(c.client.get(manifest_url(key), headers=c.mum).status_code == 404, 'no manifest yet: 404')
        body = manifest()
        r = c.put_manifest(key, body)
        check(r.status_code == 200, (r.status_code, r.text))
        got = c.client.get(manifest_url(key), headers=c.mum)
        check(got.status_code == 200, (got.status_code, got.text))
        data = got.json()
        check({k: data.get(k) for k in ('pages', 'lights', 'sky')} == body, ('the manifest round-trips', data))
        body['ownership'] = {'version': 1, 'charts': 1, 'lights': {'dev-k-light': 'CA=='}}
        check(c.put_manifest(key, body).status_code == 200, 'compact channel history is accepted')
        check(c.client.get(manifest_url(key), headers=c.panel).json()['ownership'] == body['ownership'],
              'sticky ownership survives storage and a panel read')

        # A newer manifest replaces the old one whole (a light gone is gone).
        smaller = manifest()
        del smaller['lights']['dev-hall']
        smaller['lights']['dev-k-light']['pages'] = [smaller['lights']['dev-k-light']['page']]
        check(c.put_manifest(key, smaller).status_code == 200, 'replace the manifest')
        check(c.client.get(manifest_url(key), headers=c.mum).json()['lights'] == smaller['lights'], 'replaced whole')

        bad = []
        m = manifest(); m['lights']['dev-k-light']['channel'] = 4; bad.append(('channel 4', m))
        m = manifest(); m['lights']['dev-k-light']['channel'] = -1; bad.append(('channel -1', m))
        m = manifest(pages=2); m['lights']['dev-k-light']['page'] = 2; bad.append(('page past pages', m))
        m = manifest(); m['lights']['dev-k-light']['key'] = '../../x'; bad.append(('light key not a key', m))
        m = manifest(); m['pages'] = 0; bad.append(('no pages', m))
        m = manifest(); m['lights'] = ['dev-k-light']; bad.append(('lights not a map', m))
        for pages_ in ([], [0, 0], [0, 999], [0, True], '0'):
            m = manifest(); m['lights']['dev-k-light']['pages'] = pages_; bad.append(('invalid reach pages', m))
        bad.append(('not an object', [1, 2, 3]))
        for why, body_ in bad:
            r = c.put_manifest(key, body_)
            check(r.status_code in (400, 422), (why, r.status_code, r.text))
        check(c.client.get(manifest_url(key), headers=c.mum).json()['lights'] == smaller['lights'],
              'a refused manifest left the stored one alone')


def test_non_parent_upload_is_refused():
    key = key_of(3)
    with Ctx() as c:
        for who, name, status in ((c.kid, 'a child', 403), (c.panel, 'the wall panel', 403), ({}, 'nobody', 401)):
            r = c.upload(key, 0, png(), who=who)
            check(r.status_code == status, (name, 'upload', r.status_code, r.text))
            r = c.put_manifest(key, manifest(), who=who)
            check(r.status_code == status, (name, 'manifest', r.status_code, r.text))
        check(not os.path.exists(os.path.join(bakes_dir(), key)), 'nothing was written for a refused caller')
        check(c.client.get(manifest_url(key), headers=c.mum).status_code == 404, 'no manifest from a refused caller')


def test_bad_key_and_oversize_refused():
    good = key_of(4)
    bad_keys = ('abc', 'ABCDEF0123456789ABCDEF', 'g' * 32, 'a' * 65, '0123456789abcdef_x', '0123456789abcde.')
    with Ctx() as c:
        before = set(os.listdir(twin_store.DATA_DIR)) if os.path.isdir(twin_store.DATA_DIR) else set()
        for key in bad_keys:
            r = c.upload(key, 0, png())
            check(r.status_code == 400, ('upload under a bad key', key, r.status_code, r.text))
            r = c.put_manifest(key, manifest())
            check(r.status_code == 400, ('manifest under a bad key', key, r.status_code, r.text))
            for url in (page_url(key, 0), manifest_url(key)):
                r = c.client.get(url, headers=c.mum)
                check(r.status_code in (400, 404), ('read under a bad key', url, r.status_code))
        # Traversal never escapes, whatever the router makes of it.
        for raw in ('%2e%2e', '..%2f..%2fx', '%2e%2e%2f%2e%2e'):
            r = c.client.post(f'/api/house/bakes/{raw}/0.png', content=png(),
                              headers={**c.mum, 'Content-Type': 'image/png'})
            check(r.status_code in (400, 404), ('traversal key', raw, r.status_code))
        for page in ('x', '-1', '1e3', '0x1'):
            r = c.client.post(f'/api/house/bakes/{good}/{page}.png', content=png(),
                              headers={**c.mum, 'Content-Type': 'image/png'})
            check(r.status_code in (400, 404, 422), ('bad page', page, r.status_code))
        check(not os.path.exists(os.path.join(bakes_dir(), good)), 'nothing stored under a good key with a bad page')

        r = c.upload(good, 0, b'GIF89a not a png at all')
        check(r.status_code in (400, 415), ('a body that is not a PNG', r.status_code, r.text))
        r = c.upload(good, 0, PNG_SIG + b'\0' * (CAP + 1 - len(PNG_SIG)))
        check(r.status_code == 413, ('over 16 MiB', r.status_code, r.text[:200]))
        check(not os.path.exists(stored_path(good, 0)), 'an oversize or non-PNG upload stores nothing')
        after = set(os.listdir(twin_store.DATA_DIR)) if os.path.isdir(twin_store.DATA_DIR) else set()
        check(after - before <= {'bakes'}, f'nothing written beside the bakes folder: {sorted(after - before)}')
        if os.path.isdir(bakes_dir()):
            check(all(re.match(r'^[0-9a-f]{16,64}$', n) for n in os.listdir(bakes_dir())),
                  f'only key folders under bakes: {os.listdir(bakes_dir())}')


def test_concurrent_uploads_never_tear_a_page():
    key = key_of(5)
    a, b = png(size=900, noise=True), png(size=900, noise=True)
    check(a != b and len(a) > 2_000_000, 'two big, different pages')
    with Ctx() as c:
        check(c.upload(key, 0, a).status_code == 200, 'seed the page')
        failures, seen, done = [], [], threading.Event()

        def writer(body, n):
            for _ in range(n):
                r = c.upload(key, 0, body)
                if r.status_code != 200:
                    failures.append(('upload', r.status_code, r.text[:200]))

        def reader():
            while not done.is_set():
                r = c.client.get(page_url(key, 0), headers=c.panel)
                if r.status_code != 200:
                    failures.append(('read', r.status_code, r.text[:200]))
                elif r.content == a:
                    seen.append('a')
                elif r.content == b:
                    seen.append('b')
                else:
                    failures.append(('torn read', len(r.content)))

        readers = [threading.Thread(target=reader) for _ in range(2)]
        writers = [threading.Thread(target=writer, args=(a, 6)), threading.Thread(target=writer, args=(b, 6))]
        for t in readers + writers:
            t.start()
        for t in writers:
            t.join(timeout=240)
        done.set()
        for t in readers:
            t.join(timeout=60)
        check(not any(t.is_alive() for t in readers + writers), 'every thread finished')
        check(not failures, f'every upload 200 and every read whole: {failures[:5]} ({len(failures)} in all)')
        check(seen, 'the readers read while the writers wrote')

        last = c.client.get(page_url(key, 0), headers=c.panel)
        check(last.status_code == 200 and last.content in (a, b), 'the page ends whole, one of the uploads')
        again = c.client.get(page_url(key, 0), headers={**c.panel, 'If-None-Match': last.headers.get('etag', '')})
        check(again.status_code == 304, ('the final etag names the final bytes', again.status_code))
        # Both writers end on the same key with one page: no temp files left behind.
        left = sorted(os.listdir(os.path.join(bakes_dir(), key)))
        check(left == ['0.png'], f'one page and no leftovers: {left}')


def test_prune_keeps_only_live_keys():
    from services import twin_bakes
    keys = [key_of(0x60 + i) for i in range(3)]
    with Ctx() as c:
        for k in keys:
            check(c.upload(k, 0, png(seed=3)).status_code == 200, 'seed a page')
            check(c.upload(k, 1, png(seed=4)).status_code == 200, 'seed a second page')
            check(c.put_manifest(k, manifest()).status_code == 200, 'seed a manifest')
        rounds = os.path.join(twin_store.DATA_DIR, 'keep-me.txt')
        with open(rounds, 'w', encoding='utf-8') as f:
            f.write('not a bake')
        twin_bakes.prune({keys[1]})
        for k in (keys[0], keys[2]):
            check(not os.path.exists(os.path.join(bakes_dir(), k)), f'{k} pruned from disk')
            check(c.client.get(page_url(k, 0), headers=c.panel).status_code == 404, 'a pruned page is 404')
            check(c.client.get(manifest_url(k), headers=c.panel).status_code == 404, 'a pruned manifest is 404')
        check(c.client.get(page_url(keys[1], 1), headers=c.panel).content == png(seed=4), 'the live key keeps its pages')
        check(c.client.get(manifest_url(keys[1]), headers=c.panel).status_code == 200, 'the live key keeps its manifest')
        check(os.path.exists(rounds), 'prune touches nothing outside the bakes folder')
        twin_bakes.prune([keys[1]])
        check(os.path.exists(stored_path(keys[1], 0)), 'a list of live keys works the same, and again is harmless')
        twin_bakes.prune(set())
        check(not os.path.exists(os.path.join(bakes_dir(), keys[1])), 'no live keys: every bake goes')
        check(os.path.exists(rounds), 'still nothing outside the bakes folder')


def test_wall_panel_can_read():
    key, body = key_of(7), png(seed=7)
    with Ctx() as c:
        check(c.upload(key, 0, body).status_code == 200, 'seed a page')
        check(c.put_manifest(key, manifest()).status_code == 200, 'seed a manifest')
        for who, name in ((c.panel, 'the wall panel'), (c.kid, 'a child')):
            r = c.client.get(page_url(key, 0), headers=who)
            check(r.status_code == 200 and r.content == body and r.headers.get('etag'), (name, r.status_code))
            r2 = c.client.get(page_url(key, 0), headers={**who, 'If-None-Match': r.headers['etag']})
            check(r2.status_code == 304, (name, 'revalidates', r2.status_code))
            m = c.client.get(manifest_url(key), headers=who)
            check(m.status_code == 200 and m.json().get('lights') == manifest()['lights'], (name, 'manifest', m.status_code))
            # A partial bake (Review Focus 3): a missing page is a plain 404, never an error.
            check(c.client.get(page_url(key, 3), headers=who).status_code == 404, (name, 'missing page 404'))
            check(c.client.get(manifest_url(key_of(0x77)), headers=who).status_code == 404, (name, 'missing manifest 404'))
        check(c.client.get(page_url(key, 0)).status_code == 401, 'nobody signed in reads nothing')
        check(c.client.get(manifest_url(key)).status_code == 401, 'nobody signed in reads no manifest')


def test_ktx2_magic_and_content_type():
    key = key_of(0x81)
    body = b'\xabKTX 20\xbb\r\n\x1a\n' + bytes(range(128))
    with Ctx() as c:
        r = c.upload(key, 0, body, content_type='application/octet-stream')
        check(r.status_code == 200, ('KTX2 magic accepted independently of MIME', r.text))
        got = c.client.get(page_url(key, 0), headers=c.panel)
        check(got.content == body, 'KTX2 round trips byte for byte')
        check(got.headers['content-type'].startswith('image/ktx2'), got.headers)
        check(c.upload(key, 1, b'KTX 20 fake', content_type='image/ktx2').status_code == 400,
              'MIME without the complete magic is refused')


def test_manifest_formats_and_densities():
    import copy
    body = {**manifest(), 'formats': ['ktx2', 'png'], 'densities': {'room': 8}}
    with Ctx() as c:
        key = key_of(0x82)
        check(c.put_manifest(key, body).status_code == 200, 'new manifest accepted')
        check(c.client.get(manifest_url(key), headers=c.panel).json() == body, 'metadata round trips')
        for field, value in [('formats', ['ktx2']), ('formats', ['gif', 'png']),
                             ('densities', {'room': 0}),
                             ('densities', {'room': -1}),
                             ('densities', {'sky': 2}), ('densities', {'room': True})]:
            bad = copy.deepcopy(body); bad[field] = value
            check(c.put_manifest(key, bad).status_code == 400, (field, value))
        check(c.client.get(manifest_url(key), headers=c.panel).json() == body, 'bad metadata changes nothing')


LEASE_TEMPLATE = '/api/house/bakes/{key}/lease'


def lease_url(key):
    return f'/api/house/bakes/{key}/lease'


def test_lease_reports_continuity():
    from services import twin_bakes
    key = key_of(0x72)
    clock = [1000.0]
    with Ctx() as c, patch.object(twin_bakes, '_now', side_effect=lambda: clock[0]):
        def acquire():
            r = c.client.post(lease_url(key), json={'owner': 'desk-a', 'action': 'acquire'}, headers=c.mum)
            check(r.status_code == 200, r.text)
            return r.json()
        check(acquire() == {'held': True, 'seconds': 60, 'continued': False}, 'first grant is fresh')
        clock[0] += 59
        check(acquire() == {'held': True, 'seconds': 60, 'continued': True}, 'live renewal is continued')
        clock[0] += 60
        check(acquire() == {'held': True, 'seconds': 60, 'continued': False}, 'expiry boundary is fresh')


def test_lease_serialises_bakes_of_one_key():
    """Ruling B17: one server-side lease per bake key, PARENTS, 60 s, renewed while baking."""
    from services import twin_bakes
    check(auth.resolve('POST', LEASE_TEMPLATE) == auth.PARENTS, f'POST {LEASE_TEMPLATE}: {auth.resolve("POST", LEASE_TEMPLATE)}')
    import main
    served = {(m, r.path) for r in main.app.routes for m in (getattr(r, 'methods', None) or ())}
    check(('POST', LEASE_TEMPLATE) in served, f'the app serves POST {LEASE_TEMPLATE}')
    key, other = key_of(0x70), key_of(0x71)
    clock = [1000.0]
    with Ctx() as c, patch.object(twin_bakes, '_now', side_effect=lambda: clock[0]):
        def ask(owner, action='acquire', who=None, k=key):
            return c.client.post(lease_url(k), json={'owner': owner, 'action': action},
                                 headers=c.mum if who is None else who)
        for who, name, status in ((c.kid, 'a child', 403), (c.panel, 'the wall panel', 403), ({}, 'nobody', 401)):
            r = ask('desk-a', who=who)
            check(r.status_code == status, (name, r.status_code, r.text))
        r = ask('desk-a', 'check')
        check(r.status_code == 200 and r.json().get('free') is True, ('a parent may check: the key is free', r.status_code, r.text))
        r = ask('desk-a')
        check(r.status_code == 200 and r.json().get('held') is True, ('desk A takes the lease', r.status_code, r.text))
        check(r.json().get('seconds') == 60, ('a lease lasts 60 s', r.text))
        r = ask('desk-b')
        check(r.status_code == 409, ('desk B waits while A holds it', r.status_code, r.text))
        check(ask('desk-b', 'check').json().get('free') is False, 'check says it is taken')
        check(ask('desk-b', k=other).status_code == 200, 'another key is its own lease')
        clock[0] += 50
        check(ask('desk-a').status_code == 200, 'A renews within the minute')
        clock[0] += 50
        check(ask('desk-b').status_code == 409, 'the renewal holds it past the first minute')
        check(ask('desk-b', 'release').status_code == 200 and ask('desk-b').status_code == 409,
              'B cannot release the lease A holds')
        check(ask('desk-a', 'release').status_code == 200, 'A lets go')
        check(ask('desk-b').status_code == 200, 'B takes it once A lets go')
        clock[0] += 61
        check(ask('desk-a').status_code == 200, 'a lease nobody renews lapses after 60 s')
        for bad in ({'owner': '', 'action': 'acquire'}, {'owner': 'x' * 65, 'action': 'acquire'},
                    {'owner': 'desk-a', 'action': 'steal'}, {'action': 'acquire'}):
            r = c.client.post(lease_url(key), json=bad, headers=c.mum)
            check(r.status_code in (400, 422), ('a bad lease request', bad, r.status_code))
        r = c.client.post(lease_url('nothex'), json={'owner': 'a', 'action': 'acquire'}, headers=c.mum)
        check(r.status_code == 400, ('a bad key is refused', r.status_code))


def test_live_other_owner_fences_page_and_manifest_writes():
    from services import twin_bakes
    key = key_of(0xf201)
    clock = [1000.0]
    with Ctx() as c, patch.object(twin_bakes, '_now', side_effect=lambda: clock[0]):
        check(c.upload(key, 0, png(seed=1), owner='old').status_code == 200, 'seed page')
        check(c.put_manifest(key, manifest(), owner='old').status_code == 200, 'seed manifest')
        clock[0] += 61
        r = c.client.post(lease_url(key), json={'owner': 'new', 'action': 'acquire'}, headers=c.mum)
        check(r.status_code == 200, 'new desk takes the expired lease')
        check(c.upload(key, 0, png(seed=2), owner='old').status_code == 409, 'stale page writer is fenced')
        check(c.put_manifest(key, {**manifest(), 'complete': True}, owner='old').status_code == 409,
              'stale manifest writer is fenced')
        check(c.client.get(page_url(key, 0), headers=c.panel).content == png(seed=1), 'refused page unchanged')
        check(c.client.get(manifest_url(key), headers=c.panel).json() == manifest(), 'refused manifest unchanged')
        check(twin_bakes._LEASES[key] == ('new', 1121.0), 'refused writes do not renew or steal the lease')


def test_expired_unclaimed_writes_renew_their_owner():
    from services import twin_bakes
    clock = [2000.0]
    with Ctx() as c, patch.object(twin_bakes, '_now', side_effect=lambda: clock[0]):
        for n, write in enumerate((lambda k: c.upload(k, 0, png(), owner='desk'),
                                   lambda k: c.put_manifest(k, manifest(), owner='desk'))):
            key = key_of(0xf210 + n)
            check(twin_bakes.lease(key, 'desk', 'acquire')[0], 'take lease')
            clock[0] += 61
            check(write(key).status_code == 200, 'expired but unclaimed write accepted')
            check(twin_bakes._LEASES[key] == ('desk', clock[0] + 60), 'write renews for a full minute')
            clock[0] += 50
            check(not twin_bakes.lease(key, 'other', 'acquire')[0], 'renewed writer still holds the key')


def test_own_live_writes_succeed_and_owner_is_required():
    from services import twin_bakes
    key = key_of(0xf220)
    clock = [3000.0]
    with Ctx() as c, patch.object(twin_bakes, '_now', side_effect=lambda: clock[0]):
        check(twin_bakes.lease(key, 'desk', 'acquire')[0], 'take own lease')
        clock[0] += 10
        check(c.upload(key, 0, png(), owner='desk').status_code == 200, 'own page accepted')
        check(c.put_manifest(key, manifest(), owner='desk').status_code == 200, 'own manifest accepted')
        check(twin_bakes._LEASES[key] == ('desk', 3070.0), 'own live write renews lease')
        check(c.client.post(page_url(key, 0), content=png(), headers=c.mum).status_code == 400,
              'missing owner cannot bypass fencing')
        check(c.client.put(manifest_url(key), json=manifest(), headers=c.mum).status_code == 400,
              'manifest owner required too')


def _age(key, seconds):
    folder = os.path.join(bakes_dir(), key)
    when = os.path.getmtime(folder) - seconds
    for name in os.listdir(folder):
        os.utime(os.path.join(folder, name), (when, when))
    os.utime(folder, (when, when))


def test_a_new_keys_manifest_prunes_older_keys():
    """I3: a new key's manifest keeps that key and the one before it; older bakes go."""
    from services import twin_bakes
    twin_bakes.prune(set())
    keys = [key_of(0x80 + i) for i in range(4)]
    with Ctx() as c:
        for i, k in enumerate(keys[:3]):
            check(c.upload(k, 0, png(seed=i)).status_code == 200, 'seed a page')
            check(c.put_manifest(k, manifest()).status_code == 200, 'seed a manifest')
            _age(k, 3600 * (3 - i))           # older keys were baked hours ago
        check(not os.path.exists(os.path.join(bakes_dir(), keys[0])), 'the oldest key went when a newer pair landed')
        check(c.upload(keys[3], 0, png(seed=9)).status_code == 200, 'a new key, first page')
        check(c.put_manifest(keys[3], manifest()).status_code == 200, 'and its manifest')
        left = sorted(n for n in os.listdir(bakes_dir()) if os.path.isdir(os.path.join(bakes_dir(), n)))
        check(left == sorted([keys[2], keys[3]]), ('the current key and the previous one stay', left))
        check(c.client.get(page_url(keys[2], 0), headers=c.panel).content == png(seed=2), 'the previous key keeps its page')
        # A bake in progress (pages, no manifest yet, written just now) is never pruned under it.
        check(c.upload(keys[0], 0, png(seed=5)).status_code == 200, 'a desk starts another key')
        check(c.put_manifest(keys[3], manifest()).status_code == 200, 're-save the current manifest')
        check(os.path.exists(stored_path(keys[0], 0)), 'a key written in the last minutes stays')


def test_page_index_and_manifest_are_bounded():
    """M7: page index at most 63, manifest at most 1 MiB."""
    key = key_of(0x90)
    with Ctx() as c:
        check(c.upload(key, 63, png()).status_code == 200, 'page 63 is accepted')
        r = c.upload(key, 64, png())
        check(r.status_code == 400, ('page 64 is refused', r.status_code, r.text))
        body = manifest()
        body['lights'].update({f'dev-{i:05d}-' + 'x' * 40: {'page': 0, 'channel': 0, 'key': key_of(i)} for i in range(12000)})
        r = c.put_manifest(key, body)
        check(r.status_code in (400, 413), ('an over-1 MiB manifest is refused', r.status_code))
        r = c.put_manifest(key, manifest(pages=65))
        check(r.status_code == 400, ('a manifest of 65 pages is refused', r.status_code))


def test_editor_state_says_when_lights_wait_to_rebake():
    """B15: the desk records which round it baked; the editor's state says when lights wait."""
    from services import twin_bakes
    twin_bakes.prune(set())
    key = key_of(0xa0)
    with Ctx() as c:
        def state():
            r = c.client.get('/api/house/editor/state', headers=c.mum)
            check(r.status_code == 200, (r.status_code, r.text[:300]))
            return r.json().get('bake')
        check(state() is None, ('no bake ever: nothing to say', state()))
        if twin_store.current_id() is None:
            import json
            with open(os.path.join(ROOT, 'tests', 'fixtures', 'twin_model', 'household-2026-11-09.json'), encoding='utf-8') as f:
                twin_store.push_round(json.load(f), 'build')
        current = twin_store.current_id()
        check(isinstance(current, int), ('a saved round', current))
        body = {**manifest(), 'round': current, 'complete': True}
        check(c.put_manifest(key, body).status_code == 200, 'the desk records a complete bake of this round')
        check(state() == {'waiting': False}, ('the bake is current', state()))
        check(c.put_manifest(key, {**body, 'complete': False}).status_code == 200, 'a bake part-way')
        check(state() == {'waiting': True}, ('lights still to bake', state()))
        check(c.put_manifest(key, {**body, 'complete': True, 'round': (current or 0) + 100}).status_code == 200, 'a bake of another round')
        check(state() == {'waiting': True}, ('another round: lights wait', state()))
        for bad in ('x', -1, 1.5, True):
            r = c.put_manifest(key, {**body, 'round': bad})
            check(r.status_code == 400, ('a bad round is refused', bad, r.status_code))
        r = c.put_manifest(key, {**body, 'complete': 'yes'})
        check(r.status_code == 400, ('complete is a boolean', r.status_code))
        twin = c.client.get('/api/house/twin', headers=c.mum).json()
        check(twin.get('round') == current, ('the 3D house page learns the round it draws', twin.get('round'), current))


BAKE_MODULES = ('bake/runtime', 'bake/lightmap_material', 'bake/atlas', 'bake/atlas_transport', 'bake/baker',
                'bake/bake_pass', 'bake/reach', 'bake/geometry_key', 'bake/slots', 'twin_light_math', 'bake/bake_lock', 'bake/codec', 'bake/worker_codec', 'bake/atlas_worker',
                'bake/codec_worker', 'live/real_lights')


def test_bake_modules_are_versioned():
    """I9: every bake module, the workers and live/real_lights sit in both import maps with ?v=,
    and a module a worker imports by a relative URL is revalidated, never served stale."""
    with Ctx() as c:
        for page in ('/house/twin', '/house/editor'):
            r = c.client.get(page, headers=c.mum)
            check(r.status_code == 200, (page, r.status_code))
            for name in BAKE_MODULES:
                check(re.search(r'static/twin/' + re.escape(name) + r'\.js\?v=', r.text),
                      (page, f'{name}.js is in the import map with ?v='))
            check("three-r187/three.module.js', location.href).href]" in r.text,
                  (page, 'the relative three import maps onto the same versioned three'))
        for name in ('bake/atlas', 'bake/atlas_transport', 'bake/codec', 'bake/reach', 'bake/geometry_key', 'bake/slots', 'twin_light_math',
                     'baked/tile_worker', 'baked/point_worker', 'baked/point_reader', 'baked/format', 'baked/png_tiles', 'versioned'):
            r = c.client.get(f'/static/twin/{name}.js')
            check(r.status_code == 200, (name, r.status_code))
            check('no-cache' in r.headers.get('cache-control', ''), (name, 'bake modules are revalidated', r.headers.get('cache-control')))
        r = c.client.get('/static/twin/viewing.js')
        check(r.status_code == 200 and 'no-cache' not in r.headers.get('cache-control', ''),
              ('viewing', r.status_code, r.headers.get('cache-control')))



def test_room_only_complete_manifest_and_ignored_legacy_sky():
    with Ctx() as c:
        body = manifest()
        del body['sky']
        body.update(complete=True, densities={'room': 8})
        key = key_of(0x93)
        result = c.put_manifest(key, body)
        check(result.status_code == 200, ('room-only complete manifest accepted', result.status_code, result.text))
        check(c.client.get(manifest_url(key), headers=c.panel).json() == body, 'complete room-only manifest round trips')
        body['sky'] = {'page': 999, 'channel': 99}
        body['densities']['sky'] = 0
        result = c.put_manifest(key, body)
        check(result.status_code == 200, ('legacy sky metadata is ignored', result.status_code, result.text))
        check(c.client.get(manifest_url(key), headers=c.panel).json()['lights'] == body['lights'], 'legacy metadata preserves room lights')


def test_viewer_bake_status_parent_flag_uses_authenticated_identity():
    with Ctx() as c:
        for headers, expected in ((c.mum, 'true'), (c.kid, 'false'), (c.panel, 'false')):
            response = c.client.get('/house/twin', headers=headers)
            check(response.status_code == 200, response.status_code)
            check(f'data-bake-parent="{expected}"' in response.text,
                  ('only a parent sees the editor lighting link', expected))


def test_conditional_page_reads_stat_without_opening_and_detects_damage():
    from pathlib import Path
    from services import twin_bakes
    key = key_of(0xf12)
    body = png()
    with Ctx() as c:
        saved = c.upload(key, 0, body).json()
        etag = saved['etag']
        check(all(isinstance(n, str) for n in saved['version']), 'file nanoseconds survive a JavaScript JSON round trip exactly')
        m = manifest(pages=1)
        m['pageIntegrity'] = {'0': {'size': len(body), 'digest': etag, 'version': saved['version']}}
        check(c.put_manifest(key, m).status_code == 200, 'publish integrity with the manifest')
        for integrity in ([], {'0': {**m['pageIntegrity']['0'], 'digest': 'bad\nheader'}},
                          {'0': {**m['pageIntegrity']['0'], 'version': [1, 2, 3]}}):
            check(c.put_manifest(key, {**m, 'pageIntegrity': integrity}).status_code == 400, 'invalid integrity cannot replace a publication')
        twin_bakes._PAGE_VERSIONS.clear()  # persisted digest also survives a restart
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('304 must not open page bytes')):
            for tag in (etag, '*', 'W/' + etag):
                r = c.client.get(page_url(key, 0), headers={**c.panel, 'If-None-Match': tag})
                check(r.status_code == 304, r.text)
                check(r.headers['etag'] == etag and int(r.headers['X-Bake-Size']) == len(body), r.headers)
        path = Path(stored_path(key, 0))
        path.write_bytes(b'damaged')
        r = c.client.get(page_url(key, 0), headers={**c.panel, 'If-None-Match': '*'})
        check(r.status_code == 304 and r.headers['etag'] != etag, r.headers)
        check(int(r.headers['X-Bake-Size']) == 7, r.headers)
        # Even same-size damage changes the stat identity without a file read.
        previous = r.headers['etag']
        path.write_bytes(b'changed')
        r = c.client.get(page_url(key, 0), headers={**c.panel, 'If-None-Match': '*'})
        check(r.headers['etag'] != previous, r.headers)


def test_grid_wildcard_if_none_match_uses_stat_without_opening_or_locking():
    import builtins
    from pathlib import Path
    from services import twin_bakes
    key, name = key_of(0x30B), 'f' * 32
    body = GRID_SIG + b'wildcard-stat-payload'
    with Ctx() as c:
        saved = c.upload_grid(key, name, body)
        check(saved.status_code == 200, saved.text)
        etag = saved.json()['etag']
        grid_path = Path(bakes_dir()) / key / f'grid-{name}.bin'
        real_open = builtins.open

        def no_grid_open(file, *args, **kwargs):
            if os.path.abspath(os.fspath(file)) == os.path.abspath(os.fspath(grid_path)):
                raise AssertionError('If-None-Match: * must not open the grid file')
            return real_open(file, *args, **kwargs)

        class ForbiddenLock:
            def __enter__(self):
                raise AssertionError('If-None-Match: * must not acquire the publish _LOCK')
            def __exit__(self, *exc):
                return False

        with patch.object(builtins, 'open', side_effect=no_grid_open), \
             patch.object(Path, 'read_bytes', side_effect=AssertionError('must not read grid bytes')), \
             patch.object(twin_bakes, '_LOCK', ForbiddenLock()):
            for header in ('*', 'W/*', '"other", *'):
                r = c.client.get(grid_url(key, name), headers={**c.panel, 'If-None-Match': header})
                check(r.status_code == 304 and not r.content, (header, r.status_code))
                check(r.headers['etag'] == etag and int(r.headers['X-Bake-Size']) == len(body), r.headers)
            # Cold cache (e.g. after restart) still answers 304 from stat alone.
            twin_bakes._GRID_VERSIONS.clear()
            r = c.client.get(grid_url(key, name), headers={**c.panel, 'If-None-Match': '*'})
            check(r.status_code == 304 and not r.content, ('cold cache *', r.status_code))
            check(r.headers['etag'] and int(r.headers['X-Bake-Size']) == len(body), r.headers)
            # Missing grid still answers 404 without locking or opening.
            missing = c.client.get(grid_url(key, 'e' * 32), headers={**c.panel, 'If-None-Match': '*'})
            check(missing.status_code == 404, ('missing grid *', missing.status_code))


TESTS = (
    test_lease_reports_continuity,
    test_raw_lamp_records,
    test_raw_write_keeps_an_active_key_during_pruning,
    test_grid_routes_have_their_tiers,
    test_grid_roundtrip,
    test_grid_wildcard_if_none_match_uses_stat_without_opening_or_locking,
    test_grid_rejects_bad_signature,
    test_grid_rejects_oversize,
    test_grid_accepts_gzipped_mvg1_and_validates_it,
    test_grid_names_and_keys_are_checked,
    test_grid_auth_and_shared_lease,
    test_grid_atomic_failure_preserves_previous_chunk,
    test_grid_pruned_with_key,
    test_manifest_accepts_grid_fields,
    test_editor_manifest_follows_undo_and_prefers_incomplete_matches,
    test_latest_manifest_is_parent_only_metadata_and_signatures_stay_bounded,
    test_conditional_page_reads_stat_without_opening_and_detects_damage,
    test_viewer_bake_status_parent_flag_uses_authenticated_identity,
    test_live_other_owner_fences_page_and_manifest_writes,
    test_expired_unclaimed_writes_renew_their_owner,
    test_own_live_writes_succeed_and_owner_is_required,
    test_force_round_tokens_round_trip_and_reject_invalid_values,
    test_viewer_proof_fields_round_trip_and_reject_invalid_values,
    test_room_only_complete_manifest_and_ignored_legacy_sky,
    test_routes_have_their_tiers,
    test_upload_then_download_with_etag,
    test_manifest_round_trip_and_checks,
    test_non_parent_upload_is_refused,
    test_bad_key_and_oversize_refused,
    test_concurrent_uploads_never_tear_a_page,
    test_prune_keeps_only_live_keys,
    test_wall_panel_can_read,
    test_ktx2_magic_and_content_type,
    test_manifest_formats_and_densities,
    test_lease_serialises_bakes_of_one_key,
    test_a_new_keys_manifest_prunes_older_keys,
    test_page_index_and_manifest_are_bounded,
    test_editor_state_says_when_lights_wait_to_rebake,
    test_bake_modules_are_versioned,
)


if __name__ == '__main__':
    wanted = set(sys.argv[1:])
    selected = [fn for fn in TESTS if not wanted or fn.__name__ in wanted]
    check(not wanted - {fn.__name__ for fn in selected}, 'unknown bake test')
    failed = []
    for fn in selected:
        try:
            fn()
        except Exception:
            failed.append(fn.__name__)
            print('  FAIL', fn.__name__)
            traceback.print_exc()
        else:
            print('  ok  ', fn.__name__)
    print(f'{len(selected) - len(failed)}/{len(selected)} passed')
    sys.exit(1 if failed else 0)
