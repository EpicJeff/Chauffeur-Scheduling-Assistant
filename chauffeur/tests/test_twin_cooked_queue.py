"""Cook-light-cook lifecycle with invented houses and persisted queue restarts."""
from unittest.mock import patch
import importlib
from test_twin_publish import seed, ts, Ctx, KEY, moved
from services import twin_bake_queue as q, twin_cooked


def start():
    seed()
    ts.publish(ts.current_id(), KEY)
    job = q.request_cook()
    assert q.claim('old', kinds=['lightmap']) is None
    assert q.claim('pc', kinds=['cooked'])['id'] == job['id']
    return job


def main():
    with Ctx():
        for outcome in ('done', 'failed', 'cancelled'):
            job = start()
            result = q.finish(job['id'], 'pc', False, needs_light=True)
            assert result['state'] == 'queued'
            assert q.claim('pc', kinds=['cooked']) is None
            light = q.claim('pc', kinds=['baked'])
            assert light['for_cook'] == job['id']
            if outcome == 'cancelled':
                q.cancel(light['id'])
                q.finish(light['id'], 'pc', False)
            else:
                with patch.object(q.twin_baked, 'manifest', return_value={'key': '1' * 32}):
                    q.finish(light['id'], 'pc', outcome == 'done', error='light failed' if outcome == 'failed' else None, baked_key='1' * 32)
            q.status()
            if outcome != 'done':
                assert q.get(job['id'])['state'] == outcome
            else:
                assert q.claim('pc', kinds=['cooked'])['id'] == job['id']
                assert q.finish(job['id'], 'pc', False, needs_light=True)['state'] == 'failed'
        job = start()
        own = q.enqueue(job['round'], KEY, False, 'person', kind='baked')
        result = q.finish(job['id'], 'pc', False, needs_light=True)
        assert result['waiting_for'] == own['id']
        q.cancel(job['id'])
        assert q.get(own['id'])['state'] == 'queued'
        job = start()
        moved()
        own = q.enqueue(ts.current_id(), KEY, False, 'person', kind='baked')
        result = q.finish(job['id'], 'pc', False, needs_light=True)
        assert result['waiting_for'] != own['id']
        assert q.get(own['id'])['state'] == 'queued'
        q.cancel(job['id'])
        assert q.get(own['id'])['state'] == 'queued'
        job = start()
        result = q.finish(job['id'], 'pc', False, needs_light=True)
        q.cancel(job['id'])
        assert q.get(result['waiting_for'])['state'] == 'cancelled'
        job = start()
        result = q.finish(job['id'], 'pc', False, needs_light=True)
        shared = q.enqueue(job['round'], '0' * 32, False, 'person', kind='baked')
        assert shared['id'] == result['waiting_for'] and 'for_cook' not in shared
        q.cancel(job['id'])
        assert q.get(shared['id'])['state'] == 'queued'
        for stage in ('queued', 'light', 'cooking', 'committing'):
            job = start()
            if stage == 'queued':
                # Return the first run to the queue, as a reloaded page does.
                with patch.object(q, '_now', return_value=q._now() + 601):
                    q.status()
            elif stage == 'light':
                waiting = q.finish(job['id'], 'pc', False, needs_light=True)
                light = q.claim('pc', kinds=['baked'])
            elif stage == 'committing':
                q.begin_commit(job['id'], 'pc')
            moved()
            ts.publish(ts.current_id(), KEY)
            newer = q.request_cook()
            assert newer['id'] != job['id']
            old = q.get(job['id'])
            assert old['state'] == 'cancelled' or old['cancel_requested']
            if stage == 'light':
                assert q.get(light['id'])['cancel_requested']
        job = start()
        q.begin_commit(job['id'], 'pc')
        q.cancel(job['id'])
        with patch.object(twin_cooked, 'manifest', return_value={'round':job['round']}):
            assert q.finish(job['id'], 'pc', True, cooked_key='1' * 32)['state'] == 'done'
        job = start()
        with patch.object(q, '_now', return_value=q._now() + 601):
            assert q.status()['active']['state'] == 'queued'
        q.claim('pc', kinds=['cooked'])
        with patch.object(q, '_now', return_value=q._now() + 601):
            q.status()
            assert q.get(job['id'])['state'] == 'failed'
        for phase in ('cooked:house', 'cooked:light', 'cooked:write', 'cooked:upload'):
            job = start()
            q.progress(job['id'], 'pc', 0, 1, phase)
            heartbeat = q.get(job['id'])['heartbeat']
            importlib.reload(q)
            with patch.object(q, '_now', return_value=heartbeat + 599):
                assert q.status()['active']['state'] == 'running'
            with patch.object(q, '_now', return_value=heartbeat + 601):
                assert q.status()['active']['state'] == 'queued'
            q.claim('pc', kinds=['cooked'], page_id='1' * 32)
            # A second live page cannot steal a recent lease.
            assert q.claim('pc', kinds=['cooked'], page_id='2' * 32) is None
            with patch.object(q, '_now', return_value=q._now() + 31):
                assert q.claim('pc', kinds=['cooked'], page_id='2' * 32) is None
                assert q.get(job['id'])['state'] == 'failed'
        job = start()
        assert q.finish(job['id'], 'pc', True, cooked_key='invalid')['state'] == 'failed'
    print('PASS cook dependency success/failure/cancel, reuse, owned cancellation, commit, stale runs')


if __name__ == '__main__':
    main()
