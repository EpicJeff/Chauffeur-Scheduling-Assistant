"""Offline queue contracts; all persisted data lives in the system temp directory."""
import importlib
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import traceback
from unittest.mock import patch

from test_twin_publish import seed, moved, legacy_manifest, ts, KEY
from services import twin_bake_queue as queue, twin_publish


def raises(error, fn, *args):
    try:
        fn(*args)
    except error:
        return
    raise AssertionError(f'{error.__name__} not raised')


def add(key=KEY, publish=False):
    return queue.enqueue(ts.current_id(), key, publish, 'parent-test')


def test_validation_and_deduplication():
    seed()
    raises(LookupError, queue.enqueue, 999, KEY, False, None)
    for bad in ('1', True, None):
        raises(ValueError, queue.enqueue, bad, KEY, False, None)
    raises(ValueError, add, '../bad')
    job = add()
    assert add(publish=True)['id'] == job['id']
    assert add()['publish'] is True
    job['progress']['done'] = 999
    assert queue.status()['active']['progress']['done'] == 0


def test_force_validation_upgrade_and_legacy_default():
    seed()
    for bad in (None, 1, 'true', []):
        raises(ValueError, queue.enqueue, ts.current_id(), KEY, False, None, bad)
    job = add()
    assert job['force'] is False
    upgraded = queue.enqueue(ts.current_id(), KEY, True, None, True)
    assert upgraded['id'] == job['id'] and upgraded['force'] is True and upgraded['publish'] is True
    assert add()['force'] is True
    state = json.loads(queue._path().read_text(encoding='utf-8'))
    del state['jobs'][0]['force']
    del state['jobs'][0]['kind']
    queue._path().write_text(json.dumps(state), encoding='utf-8')
    assert queue.get(job['id'])['force'] is False
    claimed = queue.claim('pc')
    assert claimed['force'] is False and claimed['kind'] == 'lightmap'
    seed()
    assert queue.enqueue(ts.current_id(), KEY, False, None, True)['force'] is True


def test_force_onto_a_running_job_queues_a_new_forced_job():
    seed()
    running = add()
    assert queue.claim('pc')['id'] == running['id']
    forced = queue.enqueue(ts.current_id(), KEY, False, None, True)
    assert forced['id'] != running['id'] and forced['state'] == 'queued' and forced['force'] is True
    old = queue.get(running['id'])
    assert old['cancel_requested'] is True and old['error'] == 'replaced'
    assert queue.enqueue(ts.current_id(), KEY, False, None, True)['id'] == forced['id']
    assert queue.finish(running['id'], 'pc', True)['error'] == 'replaced'


def test_force_onto_a_running_publish_keeps_the_publish():
    seed()
    running = add(publish=True)
    assert queue.claim('pc')['id'] == running['id']
    forced = queue.enqueue(ts.current_id(), KEY, False, None, True)
    assert forced['id'] != running['id'] and forced['force'] is True and forced['publish'] is True
    assert queue.get(running['id'])['cancel_requested'] is True


def test_force_onto_a_running_forced_job_dedupes():
    seed()
    running = queue.enqueue(ts.current_id(), KEY, False, None, True)
    assert queue.claim('pc')['id'] == running['id']
    again = queue.enqueue(ts.current_id(), KEY, False, None, True)
    assert again['id'] == running['id'] and again['cancel_requested'] is False


def test_replacement_claim_and_cancel():
    seed()
    first = add()
    second = add('b' * 16)
    old = queue.status()['recent'][0]
    assert old['id'] == first['id'] and old['state'] == 'cancelled' and old['error'] == 'replaced'
    assert queue.claim('pc')['id'] == second['id']
    assert queue.claim('other') is None
    third = add('c' * 16)
    assert queue.status()['active']['id'] == second['id']
    raises(PermissionError, queue.progress, second['id'], 'other', 1, 5, 'bake')
    raises(PermissionError, queue.finish, second['id'], 'other', True)
    assert queue.progress(second['id'], 'pc', 1, 5, 'bake') == {'cancel': True}
    assert queue.finish(second['id'], 'pc', True)['state'] == 'cancelled'
    assert queue.claim('other')['id'] == third['id']
    assert queue.cancel(third['id'])['cancel_requested']
    assert queue.finish(third['id'], 'other', False)['state'] == 'cancelled'
    job = add()
    assert queue.cancel(job['id'])['state'] == 'cancelled'
    assert queue.cancel(job['id'])['state'] == 'cancelled'
    raises(LookupError, queue.cancel, 'missing')


def test_stale_jobs_and_connected_window():
    seed()
    with patch.object(queue, '_now', return_value=100):
        job = add()
        queue.claim('pc')
        queue.progress(job['id'], 'pc', 2, 4, 'lights')
        assert queue.status()['runner'] == {'connected': True, 'name': 'pc', 'last_seen': 100, 'baker': None,
                                             'checking_baker': True}
    with patch.object(queue, '_now', return_value=131):
        assert queue.status()['runner']['connected']
        assert queue.status()['active']['state'] == 'running'
    with patch.object(queue, '_now', return_value=219):
        assert queue.status()['active']['claimed_by'] == 'pc'
    with patch.object(queue, '_now', return_value=220):
        assert not queue.status()['runner']['connected']
        current = queue.status()['active']
        assert current['state'] == 'queued' and current['claimed_by'] is None
        assert current['progress']['done'] == 2
        assert queue.claim('new')['id'] == job['id']
        raises(PermissionError, queue.progress, job['id'], 'pc', 3, 4, 'lights')
        raises(PermissionError, queue.finish, job['id'], 'pc', True)
        assert queue.status()['active']['claimed_by'] == 'new'
        queue.cancel(job['id'])
    with patch.object(queue, '_now', return_value=342):
        assert queue.claim('new') is None
        assert queue.status()['active'] is None
        assert queue.status()['recent'][0]['state'] == 'cancelled'


def test_cancel_then_rebake_and_replace_pending_job():
    for pending in (False, True):
        seed()
        first = add()
        queue.claim('pc')
        if pending:
            second = add('b' * 16)
        else:
            queue.cancel(first['id'])
        replacement = add()
        assert replacement['id'] != first['id'] and replacement['state'] == 'queued'
        assert queue.get(first['id'])['cancel_requested'] is True
        assert queue.get(first['id'])['state'] == 'running'
        if pending:
            old = queue.get(second['id'])
            assert old['state'] == 'cancelled' and old['error'] == 'replaced'
        else:
            assert queue.get(first['id'])['error'] == 'replaced'
            result = queue.finish(first['id'], 'pc', False)
            assert result['state'] == 'cancelled' and result['error'] == 'replaced'
            assert queue.get(first['id'])['error'] == 'replaced'


def test_idle_claim_does_not_write_and_presence_is_memory_only():
    seed()
    assert queue.claim('pc') is None
    assert not queue._path().exists()
    job = add()
    queue.cancel(job['id'])
    path = queue._path()
    os.utime(path, ns=(1000000000, 1000000000))
    before = (path.stat().st_mtime_ns, path.read_bytes())
    with patch.object(queue, '_now', return_value=100):
        assert queue.claim('idle-pc') is None
        assert (path.stat().st_mtime_ns, path.read_bytes()) == before
        assert queue.status()['runner'] == {'name': 'idle-pc', 'last_seen': 100, 'baker': None, 'connected': True}
    assert 'runner' not in json.loads(path.read_text(encoding='utf-8'))
    importlib.reload(queue)
    assert queue.status()['runner'] == {'name': None, 'last_seen': None, 'baker': None, 'connected': False}


def test_corrupt_queue_is_preserved_and_replaced():
    required = {'id', 'state', 'round', 'key', 'heartbeat', 'updated', 'created', 'cancel_requested'}
    seed()
    valid_job = add()
    missing_keys = [json.dumps({'jobs': [{k: v for k, v in valid_job.items() if k != missing}]})
                    for missing in sorted(required)]
    for contents in ('{broken', '{}', '{"jobs": null}', '{"jobs": {}}', '[]',
                     '{"jobs": [1]}', *missing_keys):
        seed()
        path = queue._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding='utf-8')
        bad = path.with_suffix('.json.bad')
        bad.write_text('older corrupt queue', encoding='utf-8')
        with patch.object(queue._LOG, 'warning') as warning:
            assert queue.status()['active'] is None
        warning.assert_called_once()
        assert bad.read_text(encoding='utf-8') == contents
        assert not path.exists()
        job = add()
        assert queue.get(job['id'])['state'] == 'queued'


def test_finish_validation_and_error():
    seed()
    job = add()
    queue.claim('pc')
    assert queue.finish(job['id'], 'pc', True)['error'] == 'manifest-incomplete'
    job = add()
    queue.claim('pc')
    legacy_manifest(KEY, ts.current_id(), complete=False)
    assert queue.finish(job['id'], 'pc', True)['state'] == 'failed'
    job = add()
    queue.claim('pc')
    legacy_manifest(KEY, moved())
    assert queue.finish(job['id'], 'pc', True)['error'] == 'manifest-incomplete'
    job = add()
    queue.claim('pc')
    assert len(queue.finish(job['id'], 'pc', False, 'x' * 500)['error']) == 300
    raises(PermissionError, queue.finish, job['id'], 'pc', True)


def test_finish_persists_optional_baked_count():
    seed()
    for state, count in (('done', 0), ('failed', 2), ('cancelled', 1), ('failed', None)):
        job = add()
        job_id = job['id']
        queue.claim('pc')
        if state == 'cancelled':
            queue.cancel(job_id)
        for bad in (-1, True, False, 2.0, '2', []):
            raises(ValueError, queue.finish, job_id, 'pc', False, None, None, bad)
        if state == 'done':
            legacy_manifest(KEY, job['round'])
        options = {} if count is None else {'baked': count}
        result = queue.finish(job_id, 'pc', state == 'done', message='Omitted shadows', **options)
        assert result['state'] == state
        if count == 0:
            assert 'message' not in result
        stored = queue.get(job_id)
        if count is None:
            assert 'baked' not in stored
        else:
            assert stored['baked'] == result['baked'] == count


def test_baked_ids_stay_on_the_server():
    seed()
    job = add()
    queue.claim('pc')
    queue.progress(job['id'], 'pc', 2, 4, 'bake', baked=2, baked_ids=['lamp-a', 'lamp-b'])
    for shown in (add(), queue.cancel(job['id']), queue.status()['active']):
        assert shown['baked'] == 2 and 'baked_ids' not in shown
    assert sorted(queue.get(job['id'])['baked_ids']) == ['lamp-a', 'lamp-b']


def test_finish_publish_results():
    for expected in ('published', 'skipped-draft-changed', 'skipped-not-ready'):
        seed()
        ts.published_id()
        job = add(publish=True)
        queue.claim('pc')
        legacy_manifest(KEY, job['round'])
        if expected == 'skipped-draft-changed':
            moved()
        original = twin_publish.publish
        def publish(*args):
            if expected == 'skipped-not-ready':
                raise twin_publish.PublishError(409, 'not ready')
            return original(*args)
        with patch.object(twin_publish, 'publish', side_effect=publish) as call:
            message = 'Baked without the shadows of: Test cabinet'
            result = queue.finish(job['id'], 'pc', True, baked=1, message=message + 'x' * 400)
        assert result['state'] == 'done' and result['publish_result'] == expected, result
        assert result['message'] == queue.status()['recent'][0]['message'] == (message + 'x' * 400)[:300]
        assert call.call_count == (expected != 'skipped-draft-changed')
        if expected == 'published':
            assert ts.published_bake_key() == KEY


def test_finish_cancel_matches_only_the_complete_job_result():
    bakes = queue.twin_bakes
    cases = ('no-write', 'old', 'wrong-round', 'incomplete', 'this-job')

    def rename(model):
        model['buildings'][0]['rooms'][0]['name'] = 'Same lighting'
        return model

    for force in (False, True):
        for saved in cases + (('partial-force',) if force else ()):
            seed()
            job = queue.enqueue(ts.current_id(), KEY, True, None, force)
            job_id, round_id = job['id'], job['round']
            queue.claim('pc')
            legacy_manifest(KEY, round_id)
            if saved != 'no-write':
                manifest_round = ts.update_model(rename) if saved == 'wrong-round' else round_id
                assert ts.round_lighting(manifest_round) == ts.round_lighting(round_id)
                body = {**bakes.read_manifest(KEY),
                        'bakeJob': job_id if saved != 'old' else 'b' * 16,
                        'round': manifest_round, 'complete': saved != 'incomplete',
                        'lights': {'lamp': {'key': KEY, 'page': 0, 'channel': 0}}}
                if force:
                    body['lights']['lamp']['forceRound'] = 'other-job' if saved == 'partial-force' else job_id
                bakes.lease(KEY, 'pc', 'acquire')
                bakes.save_manifest(KEY, body, 'pc')
                bakes.lease(KEY, 'pc', 'release')
            queue.cancel(job_id)
            message = 'Baked without the shadows of: Test cabinet'
            with patch.object(twin_publish, 'publish') as publish:
                result = queue.finish(job_id, 'pc', False, baked_ids=['lamp'], message=message)
            expected = 'done' if saved == 'this-job' else 'cancelled'
            assert result['state'] == expected, (force, saved, result)
            assert result.get('message') == (message if expected == 'done' else None)
            assert result['publish_result'] is None
            publish.assert_not_called()
            assert queue.status()['recent'][0]['force'] is force


def test_replacement_waits_for_commit_and_skips_old_publish():
    seed()
    job = add(publish=True)
    job_id = job['id']
    queue.claim('pc')
    assert queue.begin_commit(job_id, 'pc') == {'commit': True}
    successor = add('c' * 16)
    assert queue.get(job_id)['cancel_requested']
    assert queue.claim('other') is None
    assert queue.progress(job_id, 'pc', 1, 1, 'Saving') == {'cancel': False}
    body = {'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True, 'bakeJob': job_id}
    bakes = queue.twin_bakes
    bakes.lease(KEY, 'pc', 'acquire')
    queue.save_manifest(KEY, body, 'pc')
    bakes.lease(KEY, 'pc', 'release')
    with patch.object(twin_publish, 'publish') as publish:
        result = queue.finish(job_id, 'pc', True)
        publish.assert_not_called()
    assert result['state'] == 'done' and 'committing' not in result
    assert queue.claim('other')['id'] == successor['id']


def test_incomplete_save_reopens_cancel_and_releases_replacement():
    seed()
    job = queue.enqueue(ts.current_id(), KEY, False, None, force=True)
    job_id = job['id']
    queue.claim('pc')
    queue.begin_commit(job_id, 'pc')
    bakes = queue.twin_bakes
    body = {'pages': 1, 'lights': {}, 'round': job['round'], 'complete': False, 'bakeJob': job_id}
    bakes.lease(KEY, 'pc', 'acquire')
    queue.save_manifest(KEY, {**body, 'complete': True}, 'pc')
    assert queue.get(job_id)['manifest_saved']
    queue.save_manifest(KEY, body, 'pc')
    assert 'manifest_saved' not in queue.get(job_id)
    bakes.lease(KEY, 'pc', 'release')
    queue.cancel(job_id)
    assert queue.progress(job_id, 'pc', 1, 4, 'bake') == {'cancel': True}
    replacement = add('c' * 16)
    assert queue.claim('other') is None
    result = queue.finish(job_id, 'pc', False)
    assert result['state'] == 'cancelled' and result['partial_manifest_saved']
    assert queue.claim('other')['id'] == replacement['id']


def test_complete_manifest_stands_if_queue_write_fails():
    seed()
    job = add()
    queue.claim('pc')
    queue.begin_commit(job['id'], 'pc')
    bakes = queue.twin_bakes
    body = {'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True, 'bakeJob': job['id']}
    bakes.lease(KEY, 'pc', 'acquire')
    with patch.object(queue, '_save', side_effect=OSError('disk error')), patch.object(queue._LOG, 'exception') as log:
        assert queue.save_manifest(KEY, body, 'pc') == body
        log.assert_called_once()
        raises(OSError, queue.save_manifest, KEY, {**body, 'complete': False}, 'pc')
    bakes.lease(KEY, 'pc', 'release')


def test_swept_save_reports_its_history_on_cancel():
    for complete in (False, True):
        seed()
        with patch.object(queue, '_now', return_value=100):
            job = queue.enqueue(ts.current_id(), KEY, False, None, force=True)
            queue.claim('pc')
            queue.begin_commit(job['id'], 'pc')
            if complete:
                bakes = queue.twin_bakes
                bakes.lease(KEY, 'pc', 'acquire')
                queue.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': job['round'],
                                          'complete': True, 'bakeJob': job['id']}, 'pc')
                bakes.lease(KEY, 'pc', 'release')
        with patch.object(queue, '_now', return_value=220):
            assert queue.status()['active']['state'] == 'queued'
            result = queue.cancel(job['id'])
            assert result['state'] == 'cancelled'
            assert result['interrupted_save']
            assert result.get('manifest_saved', False) is complete


def test_complete_save_survives_overwrite_before_finish_or_stale():
    for ending in ('finish', 'failed readback', 'stale', 'reclaim'):
        seed()
        with patch.object(queue, '_now', return_value=100):
            job = add(publish=True)
            job_id = job['id']
            queue.claim('pc')
            queue.begin_commit(job_id, 'pc')
            bakes = queue.twin_bakes
            body = {'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True, 'bakeJob': job_id}
            bakes.lease(KEY, 'pc', 'acquire')
            queue.save_manifest(KEY, body, 'pc')
            bakes.save_manifest(KEY, {**body, 'bakeJob': 'b' * 16}, 'pc')
            bakes.lease(KEY, 'pc', 'release')
            if ending != 'reclaim':
                queue.cancel(job_id)
        with patch.object(queue, '_now', return_value=220), patch.object(twin_publish, 'publish') as publish:
            if ending == 'reclaim':
                claim = queue.claim('other')
                assert claim['id'] == job_id and not claim.get('manifest_saved')
                continue
            if ending == 'stale':
                queue.status()
                result = queue.get(job_id)
            elif ending == 'failed readback':
                result = queue.finish(job_id, 'pc', False, 'Unreadable page', baked=1)
            else:
                result = queue.finish(job_id, 'pc', True)
            assert result['state'] == ('failed' if ending == 'failed readback' else 'done')
            assert result['manifest_saved']
            publish.assert_not_called()


def test_stale_commit_can_be_reclaimed_and_cancelled_before_new_commit():
    seed()
    with patch.object(queue, '_now', return_value=100):
        job = add()
        job_id = job['id']
        queue.claim('pc')
        assert queue.begin_commit(job_id, 'pc') == {'commit': True}
    with patch.object(queue, '_now', return_value=220):
        claim = queue.claim('other')
        assert claim['id'] == job_id and not claim.get('committing')
        raises(PermissionError, queue.begin_commit, job_id, 'pc')
        queue.cancel(job_id)
        assert queue.begin_commit(job_id, 'other') == {'commit': False}
        assert queue.progress(job_id, 'other', 0, 1, 'Saving') == {'cancel': True}


def test_stale_cancelled_job_checks_its_saved_result():
    for saved in (False, True):
        for sweep in ('claim', 'status'):
            seed()
            with patch.object(queue, '_now', return_value=100):
                job = add(publish=True)
                job_id = job['id']
                queue.claim('pc')
                queue.begin_commit(job_id, 'pc')
                queue.cancel(job_id)
                if saved:
                    bakes = queue.twin_bakes
                    bakes.lease(KEY, 'pc', 'acquire')
                    queue.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': job['round'],
                                              'complete': True, 'bakeJob': job_id}, 'pc')
                    bakes.lease(KEY, 'pc', 'release')
            with patch.object(queue, '_now', return_value=220), patch.object(twin_publish, 'publish') as publish:
                queue.claim('other') if sweep == 'claim' else queue.status()
                result = queue.get(job_id)
                assert result['state'] == ('done' if saved else 'failed')
                assert result['error'] == (None if saved else 'The PC stopped while saving the lighting. Bake again.')
                assert 'committing' not in result
                publish.assert_not_called()


def test_failed_result_marks_only_its_own_saved_manifest():
    for saved, late_cancel in ((False, False), (True, False), (True, True)):
        seed()
        job = add(publish=late_cancel)
        queue.claim('pc')
        if late_cancel:
            queue.begin_commit(job['id'], 'pc')
            queue.cancel(job['id'])
        bakes = queue.twin_bakes
        bakes.lease(KEY, 'pc', 'acquire')
        bakes.save_manifest(KEY, {'pages': 1, 'lights': {}, 'round': job['round'], 'complete': True,
                                  'bakeJob': job['id'] if saved else 'b' * 16}, 'pc')
        bakes.lease(KEY, 'pc', 'release')
        result = queue.finish(job['id'], 'pc', False, 'Unreadable page', baked=1)
        assert result['state'] == 'failed' and result['error'] == 'Unreadable page'
        assert result['publish_result'] is None
        assert result.get('manifest_saved', False) is saved
        assert queue.status()['recent'][0].get('manifest_saved', False) is saved


def test_finish_without_manifest_write_cleans_raw_best_effort():
    bakes = queue.twin_bakes
    for delete_fails in (False, True):
        seed()
        job = add()
        queue.claim('pc')
        directory = legacy_manifest(KEY, job['round'])
        raw = directory / 'raw'
        raw.mkdir()
        (raw / 'lamp.bin').write_bytes(b'record')
        if delete_fails:
            with patch.object(bakes.shutil, 'rmtree', side_effect=PermissionError) as delete:
                assert queue.finish(job['id'], 'pc', True)['state'] == 'done'
            delete.assert_called_once_with(raw)
        else:
            assert queue.finish(job['id'], 'pc', True)['state'] == 'done'
            assert not raw.exists()


def test_persistence_and_history():
    seed()
    job = add()
    queue.claim('pc')
    importlib.reload(queue)
    assert queue.status()['active']['id'] == job['id']
    # The persisted running job supplies presence until its lease expires.
    assert queue.status()['runner']['name'] == 'pc'
    assert queue.status()['runner']['connected']
    assert queue.status()['runner']['baker'] is None
    queue.finish(job['id'], 'pc', False, 'test')
    for i in range(15):
        with patch.object(queue, '_now', return_value=2000000000 + i):
            job = add()
            queue.cancel(job['id'])
    importlib.reload(queue)
    status = queue.status()
    assert len(status['recent']) == 10
    assert status['recent'][0]['id'] == job['id']
    assert status['draft_round'] == ts.current_id()


def test_concurrent_claims_have_one_owner():
    seed()
    job = add()
    with ThreadPoolExecutor(max_workers=4) as pool:
        claimed = list(pool.map(queue.claim, ('pc1', 'pc2', 'pc3', 'pc4')))
    assert [j['id'] for j in claimed if j is not None] == [job['id']]


def test_finish_and_parent_publish_do_not_deadlock():
    seed()
    ts.published_id()
    job = add(publish=True)
    queue.claim('pc')
    other_key = 'b' * 16
    legacy_manifest(KEY, job['round'])
    legacy_manifest(other_key, job['round'])
    start = threading.Barrier(2)
    results, errors = {}, []

    def run(name, operation):
        try:
            start.wait(timeout=5)
            results[name] = operation()
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run, args=('finish', lambda: queue.finish(job['id'], 'pc', True)), daemon=True),
               threading.Thread(target=run, args=('parent', lambda: twin_publish.publish(job['round'], other_key)), daemon=True)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
    assert not any(thread.is_alive() for thread in threads), 'publish lock order deadlocked'
    assert not errors, errors
    assert results['finish']['publish_result'] == 'published'
    assert results['parent'] == {'published': job['round'], 'key': other_key, 'draft_matches': True}
    assert ts.published_id() == job['round']
    assert ts.published_bake_key() in (KEY, other_key)
    assert ts.published() == ts.current()


def test_mismatch_is_bounded_persisted_and_does_not_change_error():
    valid = {'key': 'b' * 32, 'parts': [{'id': 'building:b/level:L1/batch:kitchen',
             'label': 'Kitchen cabinets on Ground', 'key': 'a' * 16}]}
    for mismatch in (valid, None, [], {}, {'key': 42, 'parts': []},
                     {**valid, 'key': 'x' * 65}, {**valid, 'extra': True},
                     {**valid, 'parts': valid['parts'] * 401},
                     {**valid, 'parts': [None]},
                     {**valid, 'parts': [{**valid['parts'][0], 'id': 'x' * 201}]},
                     {**valid, 'parts': [{**valid['parts'][0], 'label': 3}]},
                     {**valid, 'parts': [{**valid['parts'][0], 'label': 'x' * 201}]},
                     {**valid, 'parts': [{'id': 'plan', 'label': 'Authored plan'}]},
                     {**valid, 'parts': [{**valid['parts'][0], 'key': 'x' * 65}]},
                     {**valid, 'parts': [{**valid['parts'][0], 'extra': True}]}):
        seed()
        job = add()
        queue.claim('pc')
        error = 'key-mismatch: ' + valid['key']
        result = queue.finish(job['id'], 'pc', False, error, mismatch=mismatch)
        assert result['state'] == 'failed' and result['error'] == error
        if mismatch == valid:
            assert result['mismatch'] == valid
            assert queue.get(job['id'])['mismatch'] == valid
            assert queue.status()['recent'][0]['mismatch'] == valid
            result['mismatch']['parts'].clear()
            assert queue.get(job['id'])['mismatch'] == valid
        else:
            assert 'mismatch' not in result


def test_baked_jobs_are_independent_and_require_a_complete_baked_manifest():
    seed()
    round_id = ts.current_id()
    baked = queue.enqueue(round_id, KEY, False, None, kind='baked')
    assert queue.enqueue(round_id, KEY, False, None, kind='baked')['id'] == baked['id']
    for publish, force in [(True, False), (False, True)]:
        raises(ValueError, queue.enqueue, round_id, KEY, publish, None, force, 'baked')
    lamp = add()
    assert queue.status()['active']['kind'] == 'baked'
    assert queue.claim('old')['id'] == lamp['id']
    assert queue.claim('pc', kinds=['lightmap', 'baked'], baker='ready') is None
    queue.finish(lamp['id'], 'old', False)
    assert queue.claim('pc', kinds=['baked'], baker='ready')['id'] == baked['id']
    queue.progress(baked['id'], 'pc', 1, 4, 'Baking layers')
    assert queue.status()['runner']['baker'] == 'ready'
    assert queue.claim('lamp-pc') is None
    baked_key = '9' * 32
    with patch.object(queue.twin_bakes, 'read_manifest', side_effect=AssertionError), \
            patch.object(queue.twin_bakes, 'discard_raw_if_complete', side_effect=AssertionError):
        result = queue.finish(baked['id'], 'pc', True, baked_key=baked_key)
        assert result['state'] == 'failed' and result['error'].endswith('.')
        baked = queue.enqueue(round_id, KEY, False, None, kind='baked')
        queue.claim('pc', kinds=['baked'], baker='ready')
        message = 'Baked without shadows: ' + 'a' * 400
        with patch.object(queue.twin_baked, 'manifest', return_value={'key': baked_key}) as read:
            result = queue.finish(baked['id'], 'pc', True, message=message, baked_key=baked_key)
            read.assert_called_once_with(baked_key)
        assert result['state'] == 'done' and result['bakedKey'] == baked_key
        assert queue.get(baked['id'])['message'] == message[:300]


def test_stale_baked_yields_to_lamps_then_stops_after_the_second_run():
    seed()
    kinds = ['baked', 'lightmap']
    with patch.object(queue, '_now', return_value=100):
        baked = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        assert queue.claim('pc', kinds=kinds)['id'] == baked['id']
    with patch.object(queue, '_now', return_value=101):
        lamp = add()
    with patch.object(queue, '_now', return_value=220):
        assert queue.status()['active']['id'] == lamp['id']
        assert queue.claim('pc', kinds=kinds)['id'] == lamp['id']
        queue.finish(lamp['id'], 'pc', False)
        assert queue.claim('pc', kinds=kinds)['id'] == baked['id']
    with patch.object(queue, '_now', return_value=340):
        assert queue.claim('pc', kinds=kinds) is None
        result = queue.get(baked['id'])
        assert result['state'] == 'failed'
        assert result['error'] == 'The bake stopped twice before it finished. Check the bake PC, then bake again.'


def test_baked_layout_step_may_be_silent_for_longer():
    for phase, limit in [('house', 120), ('export', 600), ('light', 600), ('upload', 600)]:
        seed()
        with patch.object(queue, '_now', return_value=100):
            job = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
            queue.claim('pc', kinds=['baked'], baker='ready')
            queue.progress(job['id'], 'pc', 0, 0, f'baked:{phase}')
        with patch.object(queue, '_now', return_value=99 + limit):
            assert queue.status()['active']['state'] == 'running', phase
        with patch.object(queue, '_now', return_value=100 + limit):
            assert queue.status()['active']['state'] == 'queued', phase


def test_same_runner_releases_abandoned_baked_claim_but_keeps_lamp_claim():
    seed()
    kinds = ['lightmap', 'baked']
    with patch.object(queue, '_now', return_value=100):
        baked = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        queue.claim('pc', kinds=kinds)
        queue.progress(baked['id'], 'pc', 0, 0, 'baked:export')
        publish = add(publish=True)
    with patch.object(queue, '_now', return_value=155):
        assert queue.claim('other', kinds=kinds) is None
        status = queue.status()
        assert status['runner']['connected'] and status['runner']['name'] == 'pc'
        assert status['active']['id'] == baked['id']
        assert status['queued_publish']['id'] == publish['id']
        assert queue.claim('pc', kinds=kinds, baker='ready')['id'] == publish['id']
        assert queue.claim('pc', kinds=kinds, baker='ready') is None
        queue.finish(publish['id'], 'pc', False)
        assert queue.claim('pc', kinds=kinds, baker='ready')['id'] == baked['id']
        assert queue.claim('pc', kinds=kinds, baker='ready') is None
        assert queue.get(baked['id'])['state'] == 'failed'


def test_lamp_only_claim_cannot_release_finished_light_without_bridge():
    seed()
    with patch.object(queue, '_now', return_value=100):
        baked = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        queue.claim('pc', kinds=['baked'], baker='ready')
        queue.progress(baked['id'], 'pc', 1, 4, 'baked:light')
        assert queue.begin_commit(baked['id'], 'pc')['commit']
        lamp = add()
    with patch.object(queue, '_now', return_value=699):
        assert queue.claim('pc', kinds=['lightmap']) is None
        assert queue.get(baked['id'])['state'] == 'running'
        assert queue.get(baked['id']).get('stale_runs', 0) == 0
    with patch.object(queue, '_now', return_value=700):
        assert queue.claim('pc', kinds=['lightmap'])['id'] == lamp['id']


def test_second_page_cannot_release_recent_work_for_the_same_runner():
    seed()
    with patch.object(queue, '_now', return_value=100):
        baked = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        queue.claim('pc', kinds=['baked'], baker='ready', page_id='a' * 32)
        lamp = add()
    with patch.object(queue, '_now', return_value=125):
        queue.progress(baked['id'], 'pc', 0, 0, 'baked:export')
    importlib.reload(queue)
    with patch.object(queue, '_now', return_value=154):
        assert queue.claim('pc', kinds=['lightmap'], baker='ready', page_id='b' * 32) is None
        assert queue.get(baked['id']).get('stale_runs', 0) == 0
    with patch.object(queue, '_now', return_value=155):
        assert queue.claim('pc', kinds=['lightmap'], baker='ready', page_id='b' * 32)['id'] == lamp['id']
        assert queue.get(baked['id'])['stale_runs'] == 1


def test_unknown_baker_remains_checking_during_and_after_recent_work():
    seed()
    with patch.object(queue, '_now', return_value=100):
        baked = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        queue.claim('pc', kinds=['baked'], baker='ready')
        queue.progress(baked['id'], 'pc', 0, 4, 'baked:light')
    importlib.reload(queue)
    with patch.object(queue, '_now', return_value=250):
        runner = queue.status()['runner']
        assert runner['connected'] and runner['baker'] is None and runner['checking_baker']
        queue.finish(baked['id'], 'pc', False)
    with patch.object(queue, '_now', return_value=400):
        runner = queue.status()['runner']
        assert not runner['connected'] and runner['checking_baker']
    with patch.object(queue, '_now', return_value=550):
        assert 'checking_baker' not in queue.status()['runner']


def test_uploaded_bake_can_deliver_its_receipt_after_a_five_minute_outage():
    seed()
    with patch.object(queue, '_now', return_value=100):
        job = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        queue.claim('pc', kinds=['baked'])
        assert queue.begin_commit(job['id'], 'pc')['commit']
    with patch.object(queue, '_now', return_value=401):
        assert queue.status()['active']['id'] == job['id']
        assert queue.status()['runner']['connected']
        with patch.object(queue.twin_baked, 'manifest', return_value={}):
            assert queue.finish(job['id'], 'pc', True, baked_key=KEY)['state'] == 'done'


def test_baked_upload_orders_with_cancel():
    seed()

    def started():
        job = queue.enqueue(ts.current_id(), KEY, False, None, kind='baked')
        queue.claim('pc', kinds=['baked'], baker='ready')
        return job['id']

    job_id = started()
    queue.cancel(job_id)
    assert queue.begin_commit(job_id, 'pc') == {'commit': False}
    assert queue.finish(job_id, 'pc', False)['state'] == 'cancelled'

    job_id = started()
    assert queue.begin_commit(job_id, 'pc') == {'commit': True}
    queue.cancel(job_id)
    assert queue.progress(job_id, 'pc', 1, 4, 'baked:upload') == {'cancel': False}
    result = queue.finish(job_id, 'pc', False, error='The upload failed.')
    assert result['state'] == 'failed' and result['error'] == 'The upload failed.' and 'committing' not in result

    job_id = started()
    queue.begin_commit(job_id, 'pc')
    queue.cancel(job_id)
    with patch.object(queue.twin_baked, 'manifest', return_value={'key': '9' * 32}):
        assert queue.finish(job_id, 'pc', True, baked_key='9' * 32)['state'] == 'done'

    job_id = started()
    queue.begin_commit(job_id, 'pc')
    queue.cancel(job_id)
    with patch.object(queue.twin_baked, 'manifest', return_value=None):
        result = queue.finish(job_id, 'pc', True, baked_key='9' * 32)
    assert result['state'] == 'failed'
    assert result['error'] == 'The baked lighting is missing or incomplete. Bake again.'


def run():
    tests = [fn for name, fn in globals().items() if name.startswith('test_')]
    failed = 0
    for fn in tests:
        try:
            fn()
            print('PASS', fn.__name__)
        except Exception:
            failed += 1
            traceback.print_exc()
    print(f'{len(tests) - failed}/{len(tests)} passed')
    return bool(failed)


if __name__ == '__main__':
    raise SystemExit(run())
