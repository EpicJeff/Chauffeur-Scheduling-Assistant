"""Published house isolation, retention and authenticated HTTP contracts (offline)."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import time
import traceback
from unittest.mock import patch

from test_twin_ha_routes import Ctx, seed, ts
from services import storage, twin_bakes as bakes

URL = '/api/house/twin'
KEY = 'a' * 16


def moved(x=333):
    def mutate(model):
        model['buildings'][0]['position'][0] = x
        return model
    return ts.update_model(mutate)


def test_upgrade_persists_once_and_reads_stay_separate():
    seed()
    row = storage.get_settings()['house_twin']
    row.pop('published', None)
    row.pop('published_key', None)
    storage.patch_settings({'house_twin': row})
    first, plan = ts.current_id(), ts.current()
    with patch.object(ts, '_save', wraps=ts._save) as save:
        assert ts.published_id() == first
        assert ts.published_id() == first
        assert save.call_count == 1
    assert storage.get_settings()['house_twin']['published'] == first
    moved()
    assert ts.published_id() == first != ts.current_id()
    assert ts.published() == plan != ts.current()
    with patch.object(ts, 'published', side_effect=AssertionError('plan read before fingerprint')):
        assert not ts.draft_matches_published()
    row = storage.get_settings()['house_twin']
    row['published'] = -999
    storage.patch_settings({'house_twin': row})
    assert ts.published_id() == ts.current_id()


def test_validation_cache_and_notifications():
    seed()
    for value, error in ((999, KeyError), ('1', ValueError), (True, ValueError), ([], ValueError)):
        try:
            ts.publish(value)
        except error:
            pass
        else:
            raise AssertionError((value, error))
    try:
        ts.publish(ts.current_id(), '../bad')
    except ValueError:
        pass
    else:
        raise AssertionError('bad key accepted')
    ts.published_id()
    ts._invalidate_reads()
    with patch.object(ts, '_read_round', wraps=ts._read_round) as read:
        model, plan = ts.current_model(), ts.current()
        assert ts.published_model() == model and ts.published() == plan
        assert read.call_count == 1, 'same round shares current cache'
    moved()
    with patch.object(ts, '_read_round', wraps=ts._read_round) as read:
        model, plan = ts.published_model(), ts.published()
        ts.published_model(); ts.published()
        assert read.call_count == 1
        model['buildings'].clear(); plan['buildings'].clear()
        assert ts.published_model()['buildings'] and ts.published()['buildings']
    calls = []
    remove = ts.add_change_listener(lambda: calls.append(ts._LOCK._is_owned()))
    try:
        assert ts.publish(ts.current_id(), KEY) == {'published': ts.current_id(), 'key': KEY}
        assert calls == [False]
        assert ts.published() == ts.current()
    finally:
        remove()


def test_history_reset_and_start_over():
    seed()
    first, plan = ts.published_id(), ts.published()
    with patch.object(ts, 'HISTORY_KEEP', 2):
        for x in range(6):
            moved(x)
    assert first in [r['id'] for r in ts.rounds()]
    before = ts.current_id()
    new = ts.reset_draft()
    assert new > before and ts.current() == plan and ts.draft_matches_published()
    # Equal plans with unequal lighting evidence cannot claim a match.
    row = storage.get_settings()['house_twin']
    next(r for r in row['rounds'] if r['id'] == new)['lighting'] = 'different'
    storage.patch_settings({'house_twin': row})
    assert not ts.draft_matches_published()
    ts.publish(first, KEY)
    ts.start_over()
    assert ts.published_id() is None and ts.published() is None
    assert ts.published_model() is None and ts.published_bake_key() is None
    try:
        ts.reset_draft()
    except ValueError:
        pass
    else:
        raise AssertionError('empty reset accepted')
    seed()
    assert ts.published_id() == ts.current_id()


def test_bake_retention_and_complete_manifest():
    seed()
    ts.publish(ts.current_id(), KEY)
    root = Path(ts.DATA_DIR) / 'bakes'
    keys = [KEY, 'b' * 16, 'c' * 16, 'd' * 16]
    old = time.time() - bakes.KEEP_RECENT_SECONDS - 100
    for i, key in enumerate(keys):
        path = root / key
        path.mkdir(parents=True)
        manifest = path / 'manifest.json'
        manifest.write_text(json.dumps({'complete': key == KEY}), encoding='utf-8')
        os.utime(manifest, (old + i, old + i))
        os.utime(path, (old + i, old + i))
    assert bakes.published_manifest_ok(KEY)
    assert not bakes.published_manifest_ok(keys[1])
    assert not bakes.published_manifest_ok('e' * 16)
    bakes._prune_older(keys[-1])
    assert {p.name for p in root.iterdir()} == {KEY, keys[-2], keys[-1]}
    bakes.prune(set())
    assert {p.name for p in root.iterdir()} == {KEY}
    # The published key does not consume the newest-other slot.
    for key in keys[1:3]:
        path = root / key
        path.mkdir()
        os.utime(path, (old, old))
    bakes._prune_older(KEY)
    assert len(list(root.iterdir())) == 2


def legacy_manifest(key, round_id, complete=True, age=100):
    path = Path(ts.DATA_DIR) / 'bakes' / key
    path.mkdir(parents=True, exist_ok=True)
    manifest = path / 'manifest.json'
    manifest.write_text(json.dumps({'pages': 1, 'lights': {}, 'round': round_id,
                                    'complete': complete}), encoding='utf-8')
    when = time.time() - bakes.KEEP_RECENT_SECONDS - age
    os.utime(manifest, (when, when))
    os.utime(path, (when, when))
    return path


def test_upgrade_records_bake_and_two_draft_saves_keep_it():
    seed()
    first = ts.current_id()
    live = legacy_manifest(KEY, first)
    row = storage.get_settings()['house_twin']
    row.pop('published', None)
    row.pop('published_key', None)
    storage.patch_settings({'house_twin': row})
    with patch.object(ts, '_save', wraps=ts._save) as save:
        assert ts.published_id() == first
        assert save.call_count == 1
        assert save.call_args.args[0]['published_key'] == KEY
    assert storage.get_settings()['house_twin']['published_key'] == KEY
    # Advancing the prune clock makes even the just-saved draft keys old enough
    # to prune; the published bake must survive on its own protection.
    with patch.object(bakes, '_now', return_value=time.time() + bakes.KEEP_RECENT_SECONDS + 100):
        for x, key in ((444, 'b' * 16), (555, 'c' * 16)):
            draft = moved(x)
            bakes.save_manifest(key, {'pages': 1, 'lights': {}, 'round': draft,
                                      'complete': True}, 'test')
    assert live.is_dir() and bakes.read_manifest(KEY)['round'] == first


def test_key_for_round_chooses_newest_complete_matching_lighting_only():
    seed()
    first = ts.current_id()
    legacy_manifest(KEY, first, age=500)
    def rename(model):
        model['buildings'][0]['rooms'][0]['name'] = 'Same lighting'
        return model
    same = ts.update_model(rename)
    assert same != first and ts.round_lighting(same) == ts.round_lighting(first)
    newest = 'b' * 16
    legacy_manifest(newest, same, age=400)
    legacy_manifest('c' * 16, first, complete=False, age=300)
    different = moved()
    assert ts.round_lighting(different) != ts.round_lighting(first)
    legacy_manifest('d' * 16, different, age=200)
    legacy_manifest('e' * 16, 999, age=100)  # removed round
    # The lookup may inspect manifests only, including when page bytes exist.
    (Path(ts.DATA_DIR) / 'bakes' / newest / '0.png').write_bytes(b'page bytes')
    read_bytes = Path.read_bytes
    def manifest_only(path):
        assert path.name == 'manifest.json', path
        return read_bytes(path)
    round_lighting, rounds = ts.round_lighting, ts.rounds
    def before_bake_lock(fn):
        def checked(*args, **kwargs):
            assert not bakes._LOCK._is_owned(), 'store read while bake lock held'
            return fn(*args, **kwargs)
        return checked
    with patch.object(Path, 'read_bytes', manifest_only), \
         patch.object(ts, 'round_lighting', side_effect=before_bake_lock(round_lighting)), \
         patch.object(ts, 'rounds', side_effect=before_bake_lock(rounds)):
        assert bakes.key_for_round(first) == newest
    assert bakes.key_for_round(999) is None
    row = storage.get_settings()['house_twin']
    next(r for r in row['rounds'] if r['id'] == first).pop('lighting', None)
    storage.patch_settings({'house_twin': row})
    assert bakes.key_for_round(first) is None


def test_key_for_round_rejects_incomplete_and_different_lighting():
    seed()
    first = ts.current_id()
    legacy_manifest(KEY, first, complete=False)
    legacy_manifest('b' * 16, moved())
    assert bakes.key_for_round(first) is None
    ts.publish(first, None)
    with patch.object(ts, '_save', wraps=ts._save) as save:
        assert ts.published_bake_key() is None
        assert not save.called, 'a missing bake is not persisted'


def test_existing_null_published_key_repairs_before_either_prune():
    for explicit_prune in (False, True):
        seed()
        first = ts.current_id()
        ts.publish(first, None)
        live = legacy_manifest(KEY, first, age=500)
        legacy_manifest('b' * 16, moved(444), age=400)
        legacy_manifest('c' * 16, moved(555), age=300)
        lookup = bakes.key_for_round
        def lookup_before_bake_lock(round_id):
            assert ts._LOCK._is_owned(), 'repair must hold the store lock'
            assert not bakes._LOCK._is_owned(), 'repair must precede the bake lock'
            return lookup(round_id)
        with patch.object(bakes, 'key_for_round', side_effect=lookup_before_bake_lock):
            if explicit_prune:
                bakes.prune(set())
            else:
                bakes.save_manifest('d' * 16, {'pages': 1, 'lights': {},
                                             'round': ts.current_id(), 'complete': True}, 'test')
        assert live.is_dir()
        assert storage.get_settings()['house_twin']['published_key'] == KEY


def test_http_null_publish_recovers_bake_or_preserves_unbaked_same_lighting():
    for have_bake in (False, True):
        seed()
        first = ts.published_id()
        with Ctx() as c, patch('services.twin_site.start_bearing_job'):
            result = c.client.post(URL + '/publish', headers=c.mum,
                                   json={'round': first, 'key': None})
            assert result.status_code == 200 and result.json()['key'] is None
            draft = moved()
            if have_bake:
                legacy_manifest(KEY, draft)
            result = c.client.post(URL + '/publish', headers=c.mum,
                                   json={'round': draft, 'key': None})
            if have_bake:
                assert result.status_code == 200, result.text
                assert result.json()['key'] == KEY
                assert ts.published_bake_key() == KEY
            else:
                assert result.status_code == 409, result.text
                assert result.json()['detail'] == 'Bake this house before publishing.'
                assert ts.published_id() == first
    # An existing null key also repairs when publishing unchanged lighting.
    seed()
    first = ts.published_id()
    legacy_manifest(KEY, first)
    with Ctx() as c, patch('services.twin_site.start_bearing_job'):
        result = c.client.post(URL + '/publish', headers=c.mum,
                               json={'round': first, 'key': None})
        assert result.status_code == 200 and result.json()['key'] == KEY


def test_http_published_preview_and_live():
    seed()
    first, plan = ts.published_id(), ts.published()
    def add_room(model):
        room = deepcopy(model['buildings'][0]['rooms'][0])
        room.update(id='draft-room', name='Draft room')
        model['buildings'][0]['rooms'].append(room)
        return model
    draft = ts.update_model(add_room)
    with Ctx() as c, patch('services.twin_site.start_bearing_job'):
        live = c.client.get(URL, headers=c.panel)
        assert live.status_code == 200, live.text
        assert live.json()['round'] == first and live.json()['plan'] == plan
        assert live.json()['bake_key'] is None
        preview = c.client.get(URL + '?draft=1', headers=c.mum)
        assert preview.status_code == 200, preview.text
        assert preview.json()['round'] == draft and preview.json()['draft'] is True
        assert preview.json()['plan'] == ts.current()
        for suffix in ('', '/revision'):
            assert c.client.get(URL + suffix + '?draft=1', headers=c.panel).status_code == 403
            assert c.client.get(URL + suffix, headers=c.mum).json()['round'] == first
            assert c.client.get(URL + suffix + '?draft=1', headers=c.mum).json()['round'] == draft
        body = c.client.get('/api/house/live', headers=c.panel)
        assert body.status_code == 200, body.text
        assert 'draft-room' not in [r['room'] for r in body.json()['rooms']]
        editor = c.client.get('/api/house/editor/state', headers=c.mum)
        assert editor.status_code == 200, editor.text
        assert editor.json()['published'] == {'round': first, 'key': None, 'matches': False}
        assert editor.json()['current_round'] == draft


def test_http_publish_validation_and_reset():
    seed()
    first = ts.published_id()
    draft = moved()
    with Ctx() as c, patch('services.twin_site.start_bearing_job'):
        def publish(round_id=draft, key=KEY):
            return c.client.post(URL + '/publish', headers=c.mum, json={'round': round_id, 'key': key})
        for value in ('1', True, None, [], 1.5):
            assert publish(value).status_code == 400
        assert publish(999).status_code == 404
        assert publish(key='../bad').status_code == 400
        assert publish(key=123).status_code == 400
        assert publish().status_code == 409
        bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': draft, 'complete': False}, 'test')
        assert publish().status_code == 409
        assert publish(key=None).status_code == 409, 'changed lighting needs a bake'
        assert ts.published_id() == first
        bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': draft, 'complete': True}, 'test')
        result = publish()
        assert result.status_code == 200, result.text
        assert result.json() == {'published': draft, 'key': KEY, 'draft_matches': True}
        assert ts.published_bake_key() == KEY
        def rename(model):
            model['buildings'][0]['rooms'][0]['name'] = 'Renamed kitchen'
            return model
        same = ts.update_model(rename)
        assert ts.round_lighting(same) == ts.round_lighting(draft)
        assert not ts.draft_matches_published(), 'matching lighting alone is not matching plans'
        result = publish(same, None)
        assert result.status_code == 200, result.text
        assert result.json()['key'] == KEY and ts.published_id() == same
        assert c.client.get(URL, headers=c.panel).json()['bake_key'] == KEY
        moved(777)
        for headers in (c.kid, c.visitor, c.panel, {}):
            for suffix, payload in (('/publish', {'round': same, 'key': KEY}), ('/draft/reset', {})):
                assert c.client.post(URL + suffix, headers=headers, json=payload).status_code in (401, 403)
        before = ts.current_id()
        reset = c.client.post(URL + '/draft/reset', headers=c.mum)
        assert reset.status_code == 200, reset.text
        assert reset.json()['round'] > before and ts.draft_matches_published()


def test_viewer_helpers_and_argyle_device_read_use_published():
    import main
    from services import agent_tools_v2, twin_ha, twin_objects
    seed()
    ts.published_id()
    live_model = ts.published_model()
    moved()
    with Ctx():
        assert main._house_ha_context()[0] == ts.current_model(), 'editor HA link stays on draft'
        assert main._house_ha_context(published=True)[0] == live_model
        with patch.object(ts, 'current_model', side_effect=AssertionError('viewer read the draft')):
            assert 'light.kitchen_ceiling' in main._house_stream_entities(area='kitchen')
            with patch.object(twin_ha, 'placements', wraps=twin_ha.placements) as placements:
                room = live_model['buildings'][0]['rooms'][0]
                _, devices = agent_tools_v2._house_design_room_devices(room)
                assert devices and placements.call_args.args[0] == live_model
            mower = {'id': 'live-mower', 'kind': 'mower', 'mower_entity': 'lawn_mower.live'}
            with patch.object(twin_objects, 'placed_objects', return_value=[mower]) as objects, \
                 patch.object(twin_objects, 'kind', return_value='mower'):
                assert main._twin_mower('live-mower') == (live_model, 'lawn_mower.live')
                assert objects.call_args.args[0] == live_model


def main():
    failed = 0
    tests = [fn for name, fn in globals().items() if name.startswith('test_') and callable(fn)]
    for fn in tests:
        try:
            fn()
            print('PASS', fn.__name__)
        except Exception:
            failed += 1
            print('FAIL', fn.__name__)
            traceback.print_exc()
    print(f'{len(tests) - failed}/{len(tests)} passed')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
