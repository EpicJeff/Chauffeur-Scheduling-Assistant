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
                q.begin_commit(job['id'], 'pc', cooked_key='1' * 32)
            moved()
            ts.publish(ts.current_id(), KEY)
            newer = q.request_cook()
            assert newer['id'] != job['id']
            old = q.get(job['id'])
            assert old['state'] == 'cancelled' or old['cancel_requested']
            if stage == 'light':
                assert q.get(light['id'])['cancel_requested']
        job = start()
        q.begin_commit(job['id'], 'pc', cooked_key='1' * 32)
        q.cancel(job['id'])
        with patch.object(twin_cooked, 'manifest', return_value={'round':job['round']}):
            assert q.finish(job['id'], 'pc', True, cooked_key='1' * 32)['state'] == 'done'
        # Finding 2: begin_commit requires a valid cooked_key for cooked jobs; stale never falsely marks done.
        job = start()
        for bad in (None, '', 'not-hex', '1' * 31):
            try:
                q.begin_commit(job['id'], 'pc', cooked_key=bad)
                raise AssertionError(f'accepted bad cooked_key {bad!r}')
            except ValueError:
                pass
        c1, c2 = '1' * 32, '2' * 32
        with patch.object(q, '_now', return_value=1000):
            assert q.begin_commit(job['id'], 'pc', cooked_key=c2) == {'commit': True}
            assert q.get(job['id'])['cooked_key'] == c2
        with patch.object(q, '_now', return_value=1601), \
                patch.object(twin_cooked, 'current', return_value={'key': c1, 'round': job['round']}), \
                patch.object(twin_cooked, 'status', return_value={}):
            q.status()
        requeued = q.get(job['id'])
        assert requeued['state'] == 'queued' and requeued['stale_runs'] == 1
        assert 'cooked_key' not in requeued, 'new run must not keep old cooked_key'
        # Even if a stale cooked_key were left on disk, claim() clears it for the new run.
        state = q._load()
        for j in state['jobs']:
            if j['id'] == job['id']:
                j['cooked_key'] = c1
        q._save(state)
        claimed_again = q.claim('pc', kinds=['cooked'])
        assert claimed_again['id'] == job['id'] and 'cooked_key' not in claimed_again
        assert 'cooked_key' not in q.get(job['id'])
        # Same scenario when cancelled before crashing: fails instead of false done.
        job = start()
        with patch.object(q, '_now', return_value=2000):
            assert q.begin_commit(job['id'], 'pc', cooked_key=c2) == {'commit': True}
            q.cancel(job['id'])
        with patch.object(q, '_now', return_value=2601), \
                patch.object(twin_cooked, 'current', return_value={'key': c1, 'round': job['round']}), \
                patch.object(twin_cooked, 'status', return_value={}):
            q.status()
        assert q.get(job['id'])['state'] == 'failed'
        # Identical re-cook (current cook already has cooked_key + round) counts as done.
        job = start()
        with patch.object(q, '_now', return_value=3000):
            assert q.begin_commit(job['id'], 'pc', cooked_key=c1) == {'commit': True}
        with patch.object(q, '_now', return_value=3601), \
                patch.object(twin_cooked, 'current', return_value={'key': c1, 'round': job['round']}), \
                patch.object(twin_cooked, 'status', return_value={}):
            q.status()
        assert q.get(job['id'])['state'] == 'done'
        # A committing cooked job with no cooked_key counts as not saved.
        job = start()
        with patch.object(q, '_now', return_value=4000):
            assert q.begin_commit(job['id'], 'pc', cooked_key=c1) == {'commit': True}
        state = q._load()
        for j in state['jobs']:
            if j['id'] == job['id']:
                j.pop('cooked_key', None)
        q._save(state)
        with patch.object(q, '_now', return_value=4601), \
                patch.object(twin_cooked, 'current', return_value={'key': c1, 'round': job['round']}), \
                patch.object(twin_cooked, 'status', return_value={}):
            q.status()
        assert q.get(job['id'])['state'] == 'queued'

        # Finding 3: waiting cook + unclaimed light job + person's lamp bake.
        with patch.object(q, '_now', return_value=5000):
            cook = start()
        with patch.object(q, '_now', return_value=5001):
            waiting = q.finish(cook['id'], 'pc', False, needs_light=True)
        # Finding 16: finish() for cooked calls _seen and keeps heartbeat=None when re-queued.
        assert waiting['state'] == 'queued' and waiting['heartbeat'] is None
        assert q._RUNNER['name'] == 'pc' and q._RUNNER['last_seen'] == 5001
        light_id = waiting['waiting_for']
        with patch.object(q, '_save', wraps=q._save) as save_spy:
            st = q.status()
            assert save_spy.call_count == 0, 'status() must not save when nothing changed'
        assert st['active']['id'] == light_id, 'ready light job beats blocked cook'
        assert st['cook_job']['id'] == cook['id']
        assert st['lighting_job'] is None
        with patch.object(q, '_now', return_value=5002):
            lamp = q.enqueue(ts.current_id(), KEY, False, 'person', kind='lightmap')
        with patch.object(q, '_save', wraps=q._save) as save_spy:
            st = q.status()
            assert save_spy.call_count == 0
        assert st['active']['id'] == light_id
        assert st['cook_job']['id'] == cook['id']
        assert st['lighting_job']['id'] == lamp['id']
        # Cancelling lamp leaves cook + light intact; cancelling cook cancels cook + light.
        q.cancel(lamp['id'])
        assert q.get(cook['id'])['state'] == 'queued' and q.get(light_id)['state'] == 'queued'
        q.cancel(cook['id'])
        assert q.get(cook['id'])['state'] == 'cancelled' and q.get(light_id)['state'] == 'cancelled'
        # When dependency fails/cancels, status() saves once (not twice).
        cook2 = start()
        waiting2 = q.finish(cook2['id'], 'pc', False, needs_light=True)
        q.cancel(waiting2['waiting_for'])
        with patch.object(q, '_save', wraps=q._save) as save_spy:
            q.status()
            assert save_spy.call_count == 1
        assert q.get(cook2['id'])['state'] == 'cancelled'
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
