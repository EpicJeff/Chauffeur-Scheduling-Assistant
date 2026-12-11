"""Online model HTTP contract and real worker, using only recorded/fake HTTP."""
import io
import json
import struct
import sys
import threading
import time
import traceback
import zipfile
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from test_twin_material_sources import FakeNet, FakeResponse, image, endless, public
from test_twin_ha_routes import Ctx, seed
from services import access_readers, auth, twin_imports
from services import twin_model_sources as sources

API = '/api/house/models'
SF = 'https://api.sketchfab.com/v3/models/door1'
MEDIA = 'https://sketchfab-prod-media.s3.amazonaws.com/model'
PH = 'https://api.polyhaven.com/assets?t=models'
MB = 1024 * 1024
TOKEN = 'offline-test-token'


def encoded(value):
    return json.dumps(value).encode()


def glb():
    raw = encoded({'asset': {'version': '2.0'}, 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}], 'accessors': [{'count': 3}]})
    raw += b' ' * (-len(raw) % 4)
    return b'glTF' + struct.pack('<IIII', 2, len(raw) + 20, len(raw), 0x4E4F534A) + raw


def sf_asset():
    return dict(uid='door1', name='Oak door', user={'displayName': 'Artist'},
                license={'label': 'CC BY 4.0', 'url': 'https://creativecommons.org/licenses/by/4.0/'},
                faceCount=123, archives={'glb': {'size': 42}, 'gltf': {'size': 80}},
                tags=[{'name': 'door'}], categories=[{'name': 'architecture'}],
                viewerUrl='https://sketchfab.com/3d-models/door1', thumbnails={'images': [
                    {'width': w, 'height': w, 'url': f'https://media.sketchfab.com/{w}.png'}
                    for w in (640, 100, 200, 300)]})


def ph_assets(count=1):
    return {f'chair{i:02}': dict(name=f'Chair {i:02}', tags=['oak'], categories=['furniture'],
        authors={'Maker': 'author'}, polycount=33,
        thumbnail_url='https://cdn.polyhaven.com/chair.png') for i in range(count)}


def sf_routes(data=b'glb bytes', fmt='glb', size=None):
    return {SF: encoded(sf_asset()), SF + '/download': encoded({fmt: {
        'url': MEDIA, 'size': len(data) if size is None else size}}), MEDIA: data}


def ph_routes(include='textures/wood.png'):
    return {PH: encoded(ph_assets()), 'https://api.polyhaven.com/files/chair00': encoded({
        'gltf': {'1k': {'gltf': {'url': 'https://dl.polyhaven.org/chair.gltf', 'size': 2,
            'include': {include: {'url': 'https://dl.polyhaven.org/wood.png', 'size': 3}}}}}}),
        'https://dl.polyhaven.org/chair.gltf': b'{}', 'https://dl.polyhaven.org/wood.png': b'png'}


def reset():
    sources._QUEUE.join()
    seed()
    sources._clear_caches()
    with sources._JOBS_LOCK:
        sources._JOBS.clear()
    sources.set_token('')


def start(c, source='sketchfab', sid='door1'):
    r = c.client.post(f'{API}/sources/{source}/{sid}/download', headers=c.mum)
    assert r.status_code == 200, r.text
    assert list(r.json()) == ['job'], r.text
    return r.json()['job']


def wait(c, jid):
    end = time.time() + 15
    while time.time() < end:
        r = c.client.get(f'{API}/online/jobs/{jid}', headers=c.mum)
        assert r.status_code == 200, r.text
        j = r.json()
        assert set(j) == {'state', 'message', 'received', 'total', 'files', 'main', 'source'}, j
        if j['state'] in ('done', 'failed'):
            return j
        time.sleep(.01)
    raise AssertionError('worker did not finish')


def refused(c, routes, words, source='sketchfab', sid='door1'):
    with patch.object(sources, '_urlopen', FakeNet(routes)):
        jid = start(c, source, sid)
        j = wait(c, jid)
    assert j['state'] == 'failed' and words in j['message'], j
    assert not (sources.staging_root() / jid).exists()
    return j


def test_search_contract_and_cache():
    reset()
    clock = [1000]
    url = 'https://api.sketchfab.com/v3/search?type=models&downloadable=true&count=24&q=door&cursor=next%2Fpage'
    net = FakeNet({url: encoded({'results': [sf_asset()], 'cursors': {'next': 'more'}})})
    with Ctx() as c, patch.object(sources, '_urlopen', net), patch.object(sources, '_now', lambda: clock[0]):
        def get():
            r = c.client.get(f'{API}/sources/sketchfab', params={'chip': 'Doors', 'cursor': 'next/page'}, headers=c.mum)
            assert r.status_code == 200, r.text
            return r.json()
        answer = get()
        assert answer['cursor'] == 'more'
        assert answer['results'] == [dict(source='sketchfab', source_id='door1', name='Oak door',
            author='Artist', licence=sf_asset()['license'], thumbnail='api/house/models/sources/sketchfab/door1/thumb',
            page=sf_asset()['viewerUrl'], triangles=123, bytes=42, tags=['door'], categories=['architecture'])]
        assert sources._THUMB_URLS[('sketchfab', 'door1')] == 'https://media.sketchfab.com/200.png'
        get(); clock[0] += 599; get()
        assert len(net.calls) == 1
        clock[0] += 2; get()
        assert len(net.calls) == 2
        assert not sources.token_set()
        r = c.client.post(f'{API}/sources/sketchfab/door1/download', headers=c.mum)
        assert r.status_code == 400 and r.json()['detail'] == 'Add your Sketchfab API token first.'


def test_sketchfab_licence_https_upgrade():
    for url, expected in [
        ('http://creativecommons.org/licenses/by/4.0/', 'https://creativecommons.org/licenses/by/4.0/'),
        ('http://example.org/licence', 'http://example.org/licence'),
        ('http://creativecommons.org.example.org/licence', 'http://creativecommons.org.example.org/licence'),
    ]:
        asset = sf_asset()
        asset['license']['url'] = url
        assert sources._row('sketchfab', 'door1', asset)['licence']['url'] == expected


def test_polyhaven_search_paging_filters_and_thumb():
    reset()
    assets = ph_assets(27)
    net = FakeNet({PH: encoded(assets), 'https://cdn.polyhaven.com/chair.png': image(size=(500, 300))})
    with Ctx() as c, patch.object(sources, '_urlopen', net):
        r = c.client.get(f'{API}/sources/polyhaven', params={'q': 'chair oak furniture'}, headers=c.mum)
        assert r.status_code == 200, r.text
        j = r.json(); assert len(j['results']) == 24 and j['cursor'] == '24'
        row = j['results'][0]
        assert row['author'] == 'Maker' and row['licence'] == sources.CC0 and row['triangles'] == 33
        assert row['page'] == 'https://polyhaven.com/a/chair00' and row['bytes'] is None
        r = c.client.get(f'{API}/sources/polyhaven', params={'cursor': j['cursor'], 'chip': 'Furniture'}, headers=c.mum)
        assert len(r.json()['results']) == 3 and r.json()['cursor'] is None
        assert len(net.fetched('api.polyhaven')) == 1
        thumb = f'{API}/sources/polyhaven/chair00/thumb'
        r = c.client.get(thumb, headers=c.mum)
        assert r.status_code == 200 and r.headers['content-type'] == 'image/png'
        from PIL import Image
        with Image.open(io.BytesIO(r.content)) as im:
            assert im.size == (256, 154)
        assert c.client.get(thumb, headers=c.mum).content == r.content
        assert net.calls.count('https://cdn.polyhaven.com/chair.png') == 1


def test_token_routes_and_setting_secrecy():
    reset()
    with Ctx() as c:
        url = f'{API}/sources/sketchfab/token'
        assert c.client.get(url, headers=c.mum).json() == {'set': False}
        r = c.client.put(url, headers=c.mum, json={'token': TOKEN})
        assert r.json() == {'set': True} and TOKEN not in r.text
        assert c.client.get(url, headers=c.mum).json() == {'set': True}
        assert TOKEN not in c.client.get('/api/settings', headers=c.mum).text
        assert TOKEN not in c.client.get('/api/settings/index', headers=c.mum).text
        r = c.client.post('/api/settings', headers=c.mum, json={'sketchfab_api_token': 'replacement'})
        assert r.status_code == 200, r.text
        from services import storage
        assert storage.get_settings()['sketchfab_api_token'] == TOKEN
        assert c.client.put(url, headers=c.mum, json={'token': ''}).json() == {'set': False}


def test_sketchfab_download_header_preference_fallback_and_files():
    reset()
    sources.set_token(TOKEN)
    routes = sf_routes()
    reply = json.loads(routes[SF + '/download'])
    reply['gltf'] = {'url': 'https://media.sketchfab.com/unwanted.zip', 'size': 100}
    routes[SF + '/download'] = encoded(reply)
    net = FakeNet(routes)
    def opened(req, timeout):
        assert req.get_header('Authorization') == ('Token ' + TOKEN if req.full_url == SF + '/download' else None)
        return net(req, timeout)
    with Ctx() as c, patch.object(sources, '_urlopen', opened):
        jid = start(c); j = wait(c, jid)
        assert j['state'] == 'done' and j['main'] == 'model.glb', j
        assert j['files'] == [{'name': 'model.glb', 'size': 9}]
        assert j['received'] >= 9 and j['total'] >= 9
        assert j['source'] == dict(site='sketchfab', id='door1', name='Oak door', author='Artist',
                                   licence=sf_asset()['license'], page=sf_asset()['viewerUrl'])
        url = f'{API}/online/jobs/{jid}/files/'
        r = c.client.get(url + 'model.glb', headers=c.mum)
        assert r.content == b'glb bytes' and r.headers['content-type'] == 'model/gltf-binary'
        assert c.client.get(url + 'secret.bin', headers=c.mum).status_code == 404
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('scene.gltf', '{}')
    with Ctx() as c, patch.object(sources, '_urlopen', FakeNet(sf_routes(out.getvalue(), 'gltf'))):
        jid = start(c); j = wait(c, jid)
        assert j['state'] == 'done' and j['main'] == 'model.zip', j


def test_refusals_and_caps():
    reset(); sources.set_token(TOKEN)
    with Ctx() as c:
        def bad_token():
            raise HTTPError(SF + '/download', 401, TOKEN, {}, None)
        refused(c, {**sf_routes(), SF + '/download': bad_token}, 'Sketchfab refused the token. Check it in the Online tab.')
        routes = sf_routes(); routes[SF + '/download'] = encoded({'glb': {'url': 'https://evil.example/a', 'size': 3}})
        refused(c, routes, "library's own")
        with patch.object(twin_imports, 'limit_mb', return_value=1):
            net = FakeNet(sf_routes(size=MB + 1))
            with patch.object(sources, '_urlopen', net):
                jid = start(c); j = wait(c, jid)
            assert j['state'] == 'failed' and not net.fetched(MEDIA)
            assert not (sources.staging_root() / jid).exists()
            routes = sf_routes(size=1); routes[MEDIA] = lambda: FakeResponse(endless())
            refused(c, routes, 'larger than')
        for entries in ([('../escape', b'x')], [(f'{i}.bin', b'') for i in range(257)]):
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w') as z:
                for name, data in entries:
                    z.writestr(name, data)
            refused(c, sf_routes(out.getvalue(), 'gltf'), 'archive')


def test_polyhaven_staging_cancel_and_traversal():
    reset()
    with Ctx() as c, patch.object(sources, '_urlopen', FakeNet(ph_routes())):
        jid = start(c, 'polyhaven', 'chair00'); j = wait(c, jid)
        assert j['state'] == 'done' and j['main'] == 'chair.gltf', j
        assert j['files'] == [{'name': 'chair.gltf', 'size': 2}, {'name': 'textures/wood.png', 'size': 3}]
        assert sources.staged_file(jid, 'textures/wood.png').read_bytes() == b'png'
        assert c.client.delete(f'{API}/online/jobs/{jid}', headers=c.mum).status_code == 200
        assert not (sources.staging_root() / jid).exists()
        assert c.client.get(f'{API}/online/jobs/{jid}/files/chair.gltf', headers=c.mum).status_code == 404
    with Ctx() as c:
        for name in ('../bad.png', '/bad.png', 'textures\\bad.png', 'C:/bad.png'):
            refused(c, ph_routes(name), 'relative', 'polyhaven', 'chair00')


def test_provenance_and_refused_rename_does_not_claim():
    reset()
    # Reuse a real valid import fixture; no source fields accepted from the page.
    with Ctx() as c, patch.object(sources, '_urlopen', FakeNet(ph_routes())):
        asset = twin_imports.create({'scene.glb': glb()}, 'Test chair', 'furniture')['id']
        url = '/api/house/editor/imports/' + asset
        jid = start(c, 'polyhaven', 'chair00'); done = wait(c, jid)
        for body in ({'name': '', 'online_job': jid}, {'name': 'Chair', 'kind': 'invalid', 'online_job': jid},
                     {'name': 'Chair', 'thumbnail': 'invalid', 'online_job': jid}):
            assert c.client.patch(url, json=body, headers=c.mum).status_code == 400
        assert not sources._JOBS[jid]['claimed']
        assert c.client.patch(url, json={'name': 'Chair', 'online_job': 'missing'}, headers=c.mum).status_code == 400
        r = c.client.patch(url, json={'name': 'Chair', 'online_job': jid}, headers=c.mum)
        assert r.status_code == 200, r.text
        assert r.json()['source'] == done['source'] == twin_imports.get(asset)['source']
        assert c.client.patch(url, json={'name': 'Chair', 'online_job': jid}, headers=c.mum).status_code == 400


def test_redirects_hosts_and_private_addresses():
    for url in ('https://media.sketchfab.com/a', 'https://sketchfab.com/a', MEDIA):
        sources._check_url(url, 'sketchfab')
    for url in ('https://evilsketchfab.com/a', 'https://anything.amazonaws.com/a',
                'http://sketchfab.com/a', 'https://sketchfab.com.evil.example/a',
                'https://sketchfab-evil.s3.amazonaws.com/a',
                'https://sketchfab-assets.s3.eu-west-1.amazonaws.com/a'):
        try:
            sources._check_url(url, 'sketchfab')
        except ValueError:
            pass
        else:
            raise AssertionError(url)
    req = Request(SF + '/download', headers={'Authorization': 'Token ' + TOKEN})
    req.chauffeur_source = 'sketchfab'
    handler = sources._GuardedRedirect()
    with patch.object(sources, '_resolve', public('8.8.8.8')):
        hop = handler.redirect_request(req, None, 302, 'Found', {}, MEDIA)
        assert hop.get_header('Authorization') is None, 'token must never follow a redirect'
    with patch.object(sources, '_resolve', public('127.0.0.1')):
        try:
            handler.redirect_request(req, None, 302, 'Found', {}, MEDIA)
        except ValueError as exc:
            assert 'public' in str(exc)
        else:
            raise AssertionError('private redirect accepted')
    assert sources._urlopen is sources._guarded_urlopen


def test_routes_parent_tiers_and_offline():
    reset()
    routes = [('GET', '/sources/{source}', '/sources/polyhaven'),
              ('GET', '/sources/{source}/{source_id}/thumb', '/sources/polyhaven/chair00/thumb'),
              ('GET', '/sources/sketchfab/token', '/sources/sketchfab/token'),
              ('PUT', '/sources/sketchfab/token', '/sources/sketchfab/token'),
              ('POST', '/sources/{source}/{source_id}/download', '/sources/polyhaven/chair00/download'),
              ('GET', '/online/jobs/{job}', '/online/jobs/nope'),
              ('GET', '/online/jobs/{job}/files/{name:path}', '/online/jobs/nope/files/a.bin'),
              ('DELETE', '/online/jobs/{job}', '/online/jobs/nope')]
    with Ctx() as c, patch.object(sources, '_urlopen', FakeNet()):
        for method, template, url in routes:
            assert auth.resolve(method, API + template) == auth.PARENTS
            assert access_readers.resolve_route(method, API + template)[1] == 'NONE'
            for headers in (c.kid, c.visitor, c.panel):
                assert c.client.request(method, API + url, headers=headers).status_code in (401, 403)
        r = c.client.get(API + '/sources/polyhaven', headers=c.mum)
        assert r.status_code == 503 and r.json()['detail'] == sources.UNREACHABLE
        assert c.client.get(API + '/sources/unknown', headers=c.mum).status_code == 404
        assert c.client.get(API + '/online/jobs/nope', headers=c.mum).status_code == 404


def test_serial_queue_and_unfinished_claim_and_cancellation():
    reset(); sources.set_token(TOKEN)
    gate, entered = threading.Event(), threading.Event()
    def held():
        def read():
            entered.set()
            assert gate.wait(10), 'test did not release worker'
        return FakeResponse([b'glb bytes'], on_read=read)
    net = FakeNet({**sf_routes(), MEDIA: held})
    with Ctx() as c, patch.object(sources, '_urlopen', net):
        try:
            first = start(c)
            assert entered.wait(10)
            assert c.client.get(f'{API}/online/jobs/{first}/files/model.glb', headers=c.mum).status_code == 404
            asset = twin_imports.create({'scene.glb': glb()}, 'Chair', 'furniture')['id']
            r = c.client.patch('/api/house/editor/imports/' + asset, headers=c.mum,
                               json={'name': 'Chair', 'online_job': first})
            assert r.status_code == 400
            queued = [start(c) for _ in range(10)]
            assert all(sources.job(j)['state'] == 'queued' for j in queued)
            assert len(net.fetched('/download')) == 1, 'only one worker may fetch'
            r = c.client.post(f'{API}/sources/sketchfab/door1/download', headers=c.mum)
            assert r.status_code == 429, r.text
            c.client.delete(f'{API}/online/jobs/{queued[0]}', headers=c.mum)
            replacement = start(c)
            queued.append(replacement)
            c.client.delete(f'{API}/online/jobs/{first}', headers=c.mum)
        finally:
            gate.set()
        sources._QUEUE.join()
        assert sources.job(first)['state'] == sources.job(queued[0])['state'] == 'failed'
        assert not (sources.staging_root() / first).exists()
        assert len(net.fetched('/download')) == 11, 'cancelled queued job must not fetch'
        assert all(sources.job(j)['state'] == 'done' for j in queued[1:])


def test_small_thumbnails_and_missing_polyhaven_thumbnail():
    reset()
    asset = sf_asset()
    asset['thumbnails']['images'] = [im for im in asset['thumbnails']['images'] if im['width'] < 200]
    asset['thumbnails']['images'].append({'width': 150, 'url': 'https://media.sketchfab.com/150.png'})
    sources._row('sketchfab', 'small', asset)
    assert sources._THUMB_URLS[('sketchfab', 'small')] == 'https://media.sketchfab.com/150.png'
    with Ctx() as c, patch.object(sources, '_urlopen', FakeNet({PH: encoded(ph_assets())})):
        r = c.client.get(f'{API}/sources/polyhaven/missing/thumb', headers=c.mum)
        assert r.status_code == 404, r.text


def test_deadline_and_zip_expanded_cap():
    reset(); sources.set_token(TOKEN)
    with Ctx() as c:
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('huge.bin', b'0' * (2 * MB + 1))
        with patch.object(twin_imports, 'limit_mb', return_value=1):
            refused(c, sf_routes(out.getvalue(), 'gltf'), 'expanded')
        clock = [1000.0]
        reads = []
        def trickle():
            def tick():
                clock[0] += 1
            response = FakeResponse(endless(512), on_read=tick)
            reads.append(response)
            return response
        with patch.object(sources, '_now', lambda: clock[0]):
            refused(c, {**sf_routes(size=1), MEDIA: trickle}, '3 minutes')
        assert reads[0].reads <= 182


def test_guarded_opener_failure_removes_staging_and_token_errors_are_plain():
    reset(); sources.set_token(TOKEN)
    # Metadata is recorded, but actual media requests use the real first-hop guard.
    metadata = FakeNet(sf_routes())
    def opened(req, timeout):
        if req.full_url == MEDIA:
            return sources._guarded_urlopen(req, timeout)
        return metadata(req, timeout)
    with Ctx() as c, patch.object(sources, '_urlopen', opened), patch.object(sources, '_resolve', public('10.0.0.1')):
        jid = start(c); result = wait(c, jid)
        assert result['state'] == 'failed' and 'public' in result['message']
        assert not (sources.staging_root() / jid).exists()
    with Ctx() as c:
        def forbidden():
            raise HTTPError(SF + '/download', 403, TOKEN, {}, None)
        result = refused(c, {**sf_routes(), SF + '/download': forbidden}, sources.TOKEN_REFUSED)
        assert TOKEN not in json.dumps(result)
    req = Request(SF)
    req.chauffeur_source = 'sketchfab'
    handler = sources._GuardedRedirect()
    with patch.object(sources, '_resolve', public('8.8.8.8')):
        for _ in range(sources.MAX_REDIRECTS):
            req = handler.redirect_request(req, None, 302, 'Found', {}, MEDIA)
        try:
            handler.redirect_request(req, None, 302, 'Found', {}, MEDIA)
        except ValueError as exc:
            assert 'too many' in str(exc)
        else:
            raise AssertionError('unbounded redirects')


def test_sweep_expiry_claim_and_table_bound():
    reset()
    orphan = sources.staging_root() / 'interrupted'
    orphan.mkdir(parents=True)
    (orphan / 'partial').write_bytes(b'partial')
    with Ctx() as c, patch.object(sources, '_urlopen', FakeNet(ph_routes())), patch.object(sources, '_SWEPT', False):
        first = start(c, 'polyhaven', 'chair00'); done = wait(c, first)
        assert done['state'] == 'done' and not orphan.exists()
        original = sources._now()
        with patch.object(sources, '_now', lambda: original + 3601):
            try:
                sources.job(first)
            except KeyError:
                pass
            else:
                raise AssertionError('stale job kept')
        assert not (sources.staging_root() / first).exists()
        jid = start(c, 'polyhaven', 'chair00'); done = wait(c, jid)
        provenance = sources.claim(jid)
        assert provenance == done['source']
        assert not (sources.staging_root() / jid).exists()
        with patch.object(sources, 'MAX_JOBS_KEPT', 3):
            for _ in range(5):
                wait(c, start(c, 'polyhaven', 'chair00'))
            assert len(sources._JOBS) == 3
        assert len(list(sources.staging_root().iterdir())) == 3


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    passed = 0
    for test in tests:
        try:
            test(); passed += 1; print('ok  ', test.__name__)
        except Exception:
            print('FAIL', test.__name__); traceback.print_exc(limit=8)
    print(f'{passed}/{len(tests)} passed')
    sys.exit(passed != len(tests))
