"""Published house isolation, retention and authenticated HTTP contracts (offline)."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
from unittest.mock import patch

from test_twin_ha_routes import Ctx, seed as seed_house, ts
from services import storage, twin_bakes as bakes

URL = '/api/house/twin'
KEY = 'a' * 16
_DATA = tempfile.TemporaryDirectory(prefix='twin_publish_')
_SEEDS = 0


def seed():
    # Each simulated store has its own root, as persistent round caches require.
    global _SEEDS
    _SEEDS += 1
    ts.DATA_DIR = str(Path(_DATA.name) / str(_SEEDS))
    seed_house()
    # Tests begin at upgrade, before the first published read.
    row = storage.get_settings()['house_twin']
    row.pop('published', None)
    row.pop('published_key', None)
    ts._save(row)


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
        assert read.call_count == 0, 'published snapshot survives the draft edit'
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
    ts._save(row)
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
    # Historical bake fixtures must postdate their referenced round as real
    # bakes do. Keep the intended age/order for retention and newest-key tests.
    row = storage.get_settings()['house_twin']
    for record in row['rounds']:
        if record['id'] == round_id and datetime.fromisoformat(record['created']).timestamp() > when:
            record['created'] = datetime.fromtimestamp(when - 1, timezone.utc).isoformat()
            ts._save(row)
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


def test_plant_revisions_gate_bake_selection():
    from services import twin_plant_mixes, twin_plants

    seed()
    def plant_bed(model):
        model.setdefault('site', {})['beds'] = [
            {'id': 'bed', 'polygon': [[0, 0], [5, 0], [0, 5]], 'plants': {'mix': 'mix-test'}}]
        return model
    round_id = ts.update_model(plant_bed)
    path = legacy_manifest(KEY, round_id) / 'manifest.json'
    manifest = json.loads(path.read_bytes())
    species = {'id': 'plant-test', 'revision': 3}
    mix = {'id': 'mix-test', 'revision': 2, 'rows': [{'plant': {'species': species['id']}}]}
    with patch.object(twin_plants, 'get', return_value=species), patch.object(twin_plant_mixes, 'get', return_value=mix):
        assert bakes.key_for_round(round_id) is None
        manifest['plantRevisions'] = {'plant_mixes': {'mix-test': 2}, 'mix_species': {'plant-test': 3}}
        bakes.save_manifest(KEY, manifest, 'test')
        assert bakes.key_for_round(round_id) == KEY
        species['revision'] += 1
        assert bakes.key_for_round(round_id) is None
        assert bakes.editor_manifest()['plantRevisionsCurrent'] is False


def test_unreadable_plant_records_use_browser_missing_revisions():
    from services import twin_plant_mixes, twin_plants

    seed()
    def plant_bed(model):
        model.setdefault('site', {})['beds'] = [
            {'id': f'bed-{i}', 'polygon': [[0, 0], [5, 0], [0, 5]], 'plants': {'mix': mix}}
            for i, mix in enumerate(('mix-damaged', 'mix-healthy'))]
        return model

    round_id = ts.update_model(plant_bed)
    twin_plant_mixes.root().mkdir(parents=True, exist_ok=True)
    twin_plants.root().mkdir(parents=True, exist_ok=True)
    (twin_plant_mixes.root() / 'mix-damaged.json').write_text('{', encoding='utf-8')
    (twin_plant_mixes.root() / 'mix-healthy.json').write_text(json.dumps({
        'id': 'mix-healthy', 'revision': 8, 'rows': [{'plant': {'species': 'plant-damaged'}}],
    }), encoding='utf-8')
    (twin_plants.root() / 'plant-damaged.json').write_text('{', encoding='utf-8')
    manifest = {'pages': 1, 'lights': {}, 'round': round_id, 'complete': True, 'plantRevisions': {
        'plant_mixes': {'mix-damaged': None, 'mix-healthy': 8}, 'mix_species': {'plant-damaged': None},
    }}
    bakes.save_manifest(KEY, manifest, 'test')
    assert bakes.key_for_round(round_id) == KEY
    ts.publish(round_id, KEY)
    assert ts.published_bake_key() == KEY
    current = bakes.editor_manifest()
    assert current['key'] == KEY and current.get('plantRevisionsCurrent', True) is True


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


def test_http_null_publish_always_requires_an_explicit_key():
    for have_bake in (False, True):
        seed()
        first = ts.published_id()
        if have_bake:
            legacy_manifest(KEY, first)
        with Ctx() as c, patch('services.twin_site.start_bearing_job'):
            for round_id in (first, moved()):
                result = c.client.post(URL + '/publish', headers=c.mum,
                                       json={'round': round_id, 'key': None})
                assert result.status_code == 409, result.text
                assert result.json()['detail'] == 'Bake this house before publishing.'
                assert ts.published_id() == first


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
        preview_live = c.client.get('/api/house/live?draft=1', headers=c.mum)
        assert preview_live.status_code == 200, preview_live.text
        assert 'draft-room' in [r['room'] for r in preview_live.json()['rooms']]
        assert c.client.get('/api/house/live?draft=1', headers=c.panel).status_code == 403
        editor = c.client.get('/api/house/editor/state', headers=c.mum)
        assert editor.status_code == 200, editor.text
        assert editor.json()['published'] == {'round': first, 'key': None, 'matches': False, 'lighting': ts.round_lighting(first)}
        assert editor.json()['current_round'] == draft


def test_http_draft_mower_and_stream_guards():
    import main
    from services import twin_objects, ha_api
    seed()
    published = ts.published_id()
    moved()
    draft_model = ts.current_model()
    mower = {'id': 'draft-mower', 'kind': 'mower', 'mower_entity': 'lawn_mower.draft'}
    def objects(model):
        return [mower] if model == draft_model else []
    with Ctx() as c, patch.object(twin_objects, 'placed_objects', side_effect=objects), \
         patch.object(twin_objects, 'kind', return_value='mower'), patch.object(ha_api, 'is_available', return_value=False):
        for suffix in ('areas', 'job'):
            url = URL + '/mowers/draft-mower/' + suffix
            assert c.client.get(url, headers=c.mum).status_code == 400
            result = c.client.get(url + '?draft=1', headers=c.mum)
            assert result.status_code == 200, result.text
            assert c.client.get(url + '?draft=1', headers=c.panel).status_code == 403
        assert c.client.get('/api/ha/stream?draft=1', headers=c.panel).status_code == 403
        assert c.client.post(URL + '/mowers/draft-mower/mow?draft=1', headers=c.panel, json={'zones':['x']}).status_code == 403
        with patch.object(main, '_house_ha_context', wraps=main._house_ha_context) as context:
            main._house_stream_entities(draft=True)
            assert context.call_args.kwargs['published'] is False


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
        assert result.status_code == 409, result.text
        assert ts.published_id() == draft
        result = publish(same, KEY)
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


def test_start_over_rejects_manifest_from_colliding_old_round():
    seed()
    old_round = ts.current_id()
    bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': old_round,
                              'complete': True}, 'test')
    manifest = Path(ts.DATA_DIR) / 'bakes' / KEY / 'manifest.json'
    os.utime(manifest, (1, 1))
    model = ts.current_model()
    lighting = ts.round_lighting(old_round)
    ts.start_over()
    for _ in range(old_round):
        with ts._LOCK:
            rebuilt = ts._append_round(ts._state(), deepcopy(model), 'build')
    assert rebuilt == old_round and ts.round_lighting(rebuilt) == lighting
    assert bakes.key_for_round(rebuilt) is None
    assert ts.published_bake_key() is None
    ts.publish(rebuilt, None)
    assert ts.published_bake_key() is None


def test_upgrade_append_preserves_pre_edit_display_without_published_read():
    seed()
    first = ts.current_id()
    row = storage.get_settings()['house_twin']
    row.pop('published', None)
    row.pop('published_key', None)
    storage.patch_settings({'house_twin': row})
    draft = moved()
    assert ts.published_id() == first != draft
    assert ts.published_bake_key() is None


def test_matching_uses_cached_refs_and_memo_across_reads_and_edits():
    from services import twin_model_bridge
    seed()
    ts.published_id()
    moved()
    ts.reset_draft()  # Equal plans with different ids exercise the comparison.
    assert ts.current_id() != ts.published_id()
    with patch.object(twin_model_bridge, 'flatten', wraps=twin_model_bridge.flatten) as flatten, \
         patch.object(ts, 'deepcopy', wraps=ts.deepcopy) as copy:
        assert ts.draft_matches_published()
        first_flatten_count, first_copy_count = flatten.call_count, copy.call_count
        assert first_flatten_count == 2, 'flatten each plan once'
        assert ts.draft_matches_published()
        assert flatten.call_count == first_flatten_count
        # State snapshots may copy the row; full cached plans must never be copied.
        cached_plans = (ts._READ_PLAN, ts._PUBLISHED_READ_PLAN)
        assert not any(call.args[0] is plan for call in copy.call_args_list for plan in cached_plans)
        assert copy.call_count >= first_copy_count
    restored_model = ts.current_model()
    with patch.object(ts, '_read_round', wraps=ts._read_round) as read:
        moved(888)
        assert not ts.draft_matches_published()
        ts.update_model(lambda _: deepcopy(restored_model))
        assert ts.draft_matches_published()
        assert not read.called, 'published cache survives draft writes'
    with patch.object(ts, '_current_plan_ref', side_effect=AssertionError('memo missed')):
        assert ts.draft_matches_published()


def test_missing_key_scan_memo_and_manifest_save_invalidation():
    seed()
    first = ts.published_id()
    ts.publish(first, None)
    with patch.object(bakes, 'key_for_round', wraps=bakes.key_for_round) as scan:
        assert ts.published_bake_key() is None
        assert ts.published_bake_key() is None
        assert scan.call_count == 1
        bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': first,
                                  'complete': False}, 'test')
        assert ts.published_bake_key() is None
        assert scan.call_count == 2
        assert ts.published_bake_key() is None
        assert scan.call_count == 2
        # Updating an existing manifest need not change the bakes directory mtime.
        root = Path(ts.DATA_DIR) / 'bakes'
        before = root.stat()
        bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': first,
                                  'complete': True}, 'test')
        os.utime(root, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert ts.published_bake_key() == KEY
        assert scan.call_count == 3


def test_missing_key_scan_retries_on_directory_and_store_changes():
    seed()
    first = ts.published_id()
    ts.publish(first, None)
    with patch.object(bakes, 'key_for_round', wraps=bakes.key_for_round) as scan:
        assert ts.published_bake_key() is None
        root = Path(ts.DATA_DIR) / 'bakes'
        root.mkdir()
        assert ts.published_bake_key() is None
        assert scan.call_count == 2
        moved()
        assert ts.published_bake_key() is None
        assert scan.call_count == 3


def test_http_unknown_lighting_null_key_rejected_including_same_round():
    seed()
    first = ts.published_id()
    draft = moved()
    row = storage.get_settings()['house_twin']
    for record in row['rounds']:
        record.pop('lighting', None)
    ts._save(row)
    with Ctx() as c:
        response = c.client.post(URL + '/publish', headers=c.mum,
                                 json={'round': draft, 'key': None})
        assert response.status_code == 409, response.text
        assert response.json()['detail'] == 'Bake this house before publishing.'
        response = c.client.post(URL + '/publish', headers=c.mum,
                                 json={'round': first, 'key': None})
        assert response.status_code == 409, response.text


def test_http_revision_tracks_key_and_preview_omits_published_key():
    seed()
    first = ts.published_id()
    with Ctx() as c, patch('services.twin_site.start_bearing_job'):
        before = c.client.get(URL + '/revision', headers=c.panel).json()
        assert 'bake' in before and before['bake'] is None
        ts.publish(first, KEY)
        after = c.client.get(URL + '/revision', headers=c.panel).json()
        assert after['round'] == before['round'] and after['bake'] == KEY
        live = c.client.get(URL, headers=c.panel).json()
        assert live['bake_key'] == KEY and live['revision']['bake'] == KEY
        moved()
        preview = c.client.get(URL + '?draft=1', headers=c.mum).json()
        assert 'bake_key' not in preview and preview['revision']['bake'] is None
        revision = c.client.get(URL + '/revision?draft=1', headers=c.mum).json()
        assert revision['bake'] is None


def test_http_explicit_key_requires_known_matching_lighting():
    seed()
    first = ts.published_id()
    draft = moved()
    with Ctx() as c:
        def publish():
            return c.client.post(URL + '/publish', headers=c.mum,
                                 json={'round': draft, 'key': KEY})
        for manifest_round in (first, 999, None):
            body = {'pages': 1, 'lights': {}, 'complete': True}
            if manifest_round is not None:
                body['round'] = manifest_round
            bakes.save_manifest(KEY, body, 'test')
            response = publish()
            assert response.status_code == 409, (manifest_round, response.text)
            assert response.json()['detail'] == 'Bake this house before publishing.'
        bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': draft,
                                  'complete': True}, 'test')
        row = storage.get_settings()['house_twin']
        next(r for r in row['rounds'] if r['id'] == draft).pop('lighting', None)
        ts._save(row)
        assert publish().status_code == 409, 'unknown lighting is never evidence'


def test_reset_matching_draft_keeps_round_and_history():
    seed()
    first = ts.published_id()
    before = ts.rounds()
    assert ts.reset_draft() == first and ts.rounds() == before
    moved()
    restored = ts.reset_draft()
    assert restored != first and ts.draft_matches_published()
    before = ts.rounds()
    assert ts.reset_draft() == restored and ts.rounds() == before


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


def test_cook_request_failure_does_not_break_publish():
    from services import twin_bake_queue, twin_publish
    with Ctx() as c:
        seed()
        round_id = ts.current_id()
        legacy_manifest(KEY, round_id)
        with patch.object(twin_bake_queue, 'request_cook', side_effect=RuntimeError('test cook failure')):
            response = c.client.post('/api/house/twin/publish', headers=c.mum,
                                     json={'round': round_id, 'key': KEY})
        assert response.status_code == 200, response.text
        assert response.json()['published'] == round_id


if __name__ == '__main__':
    sys.exit(main())
