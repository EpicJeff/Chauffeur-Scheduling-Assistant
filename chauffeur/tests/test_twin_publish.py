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
