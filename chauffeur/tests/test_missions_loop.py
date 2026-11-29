"""Offline acceptance checks for the independent mission scheduler and timing."""
import asyncio
import inspect
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch

from harness import check
from services import missions, storage, planned
import main


@contextmanager
def fresh():
    for table in (storage.missions_table, storage.mission_steps_table, storage.app_state_table,
                  storage.projects_table, storage.members_table):
        table.truncate()
    missions.WAKE.clear()
    missions.STOP.clear()
    with patch.object(storage, 'get_settings', lambda: {'missions_enabled': True}), \
         patch.object(missions, '_dm_person', lambda *a, **k: None):
        try:
            yield
        finally:
            missions.WAKE.clear()
            missions.STOP.clear()


def make(**fields):
    return storage.add_mission(dict(goal='offline goal', origin_kind='manual', tier='flash', **fields))


def scenario_runnable_mission_takes_three_steps_without_sleep():
    with fresh():
        mid = make()
        script = iter([{'action': 'tool', 'tool': 'get_current_state', 'args': {}},
                       {'action': 'tool', 'tool': 'get_current_state', 'args': {}},
                       {'action': 'finish', 'summary': 'Done'}])
        from services import agent_tools_v2
        epoch = time.time()
        with patch.object(missions, '_llm', lambda *a: next(script)), \
             patch.object(agent_tools_v2, 'execute_tool', lambda *a, **k: {'status': 'ok'}), \
             patch.object(time, 'sleep', side_effect=AssertionError('scheduler slept')), \
             patch.object(time, 'time', return_value=epoch):
            result = missions.run_until_idle()
        check(result == {'advanced': 3, 'stopped': 'idle'}, result)
        check(storage.get_mission(mid)['step_count'] == 3, 'all three planner steps ran')


def scenario_idle_loop_wakes_on_launch_within_one_second():
    with fresh():
        waiting, stepped = threading.Event(), threading.Event()
        wake = missions.WAKE
        class ObservedEvent:
            def wait(self, timeout):
                waiting.set()
                return wake.wait(timeout)
            def clear(self):
                wake.clear()
            def set(self):
                wake.set()
        async def run():
            task = asyncio.create_task(main.missions_loop())
            try:
                check(await asyncio.to_thread(waiting.wait, 1), 'loop reached its idle wait')
                start = time.monotonic()
                launched = missions.launch('offline launch', tier='flash', count_launch=False)
                check(launched['status'] == 'launched', launched)
                check(await asyncio.to_thread(stepped.wait, 1), 'launch woke first step within 1 s')
                check(time.monotonic() - start < 1, 'launch did not wait for the 30 s poll')
            finally:
                task.cancel()
                wake.set()  # release the executor waiter on test shutdown
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        def planner(*a):
            stepped.set()
            return {'action': 'finish', 'summary': 'Done'}
        with patch.object(missions, 'WAKE', ObservedEvent()), patch.object(missions, '_llm', planner):
            asyncio.run(run())


def scenario_no_progress_mission_does_not_spin():
    with fresh():
        make(paused_by_project=True)
        with patch.object(missions, 'step', wraps=missions.step) as step, \
             patch.object(time, 'sleep', side_effect=AssertionError('scheduler slept')):
            result = missions.run_until_idle()
        check(result == {'advanced': 1, 'stopped': 'no_progress'} and step.call_count == 1, result)


def scenario_loop_exception_waits_not_spins():
    async def run():
        task = asyncio.create_task(main.missions_loop())
        try:
            check(await asyncio.to_thread(waiting.wait, 1), 'exception path waits on event')
            check(calls == [30] and runner.call_count == 1, (calls, runner.call_count))
            check(log.call_count == 1 and 'Missions loop error' in log.call_args[0][0], 'error logged')
        finally:
            task.cancel()
            release.set()
            try:
                await task
            except asyncio.CancelledError:
                pass
    waiting, release, calls = threading.Event(), threading.Event(), []
    class Event:
        def wait(self, timeout):
            calls.append(timeout)
            waiting.set()
            return release.wait(1)
        def clear(self):
            release.clear()
    with fresh(), patch.object(missions, 'WAKE', Event()), \
         patch.object(missions, 'run_until_idle', side_effect=RuntimeError('offline boom')) as runner, \
         patch.object(main.logger, 'exception') as log:
        asyncio.run(run())


def scenario_step_rows_carry_started_and_ended():
    for raises in (False, True):
        with fresh():
            mid = make()
            prior = storage.add_mission_step(mid, {'kind': 'note', 'name': 'old'})
            clock = [1010.0]
            def once(mission):
                for name in ('first', 'second'):
                    storage.add_mission_step(mid, {'kind': 'note', 'name': name})
                clock[0] = 1012.5
                if raises:
                    raise RuntimeError('after writing steps')
            original = storage.update_mission_step
            writes = []
            def update(sid, fields):
                writes.append((sid, fields))
                return original(sid, fields)
            with patch.object(missions, '_step_once', once), \
                 patch.object(time, 'time', lambda: clock[0]), \
                 patch.object(storage, 'update_mission_step', update):
                try:
                    missions.step(storage.get_mission(mid))
                    check(not raises, 'exception must propagate')
                except RuntimeError:
                    check(raises, 'unexpected exception')
            rows = storage.get_mission_steps(mid)
            check(rows[0]['id'] == prior and 'started_at' not in rows[0], 'old rows untouched')
            check(len(writes) == 2, 'one timing write per new row')
            check(all(r['started_at'] == 1010.0 and r['ended_at'] == 1012.5 for r in rows[1:]), rows)


def scenario_push_loop_no_longer_calls_missions_tick():
    source = inspect.getsource(main.push_notification_loop)
    check('_missions_svc.tick' not in source and 'missions.tick' not in source, 'push loop independent')


def scenario_disabled_max_and_serial_execution():
    with fresh():
        make()
        with patch.object(storage, 'get_settings', lambda: {'missions_enabled': False}), \
             patch.object(planned, 'reconcile', side_effect=AssertionError('disabled must return')):
            check(missions.run_until_idle() == {'advanced': 0, 'stopped': 'idle'}, 'disabled returns at once')
        entered, release = threading.Event(), threading.Event()
        active, peak = [0], [0]
        results = []
        def once(mission):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            entered.set()
            release.wait(1)
            storage.update_mission(mission['id'], {'step_count': mission['step_count'] + 1})
            active[0] -= 1
        with patch.object(missions, '_step_once', once):
            threads = [threading.Thread(target=lambda: results.append(missions.run_until_idle(max_steps=1))) for _ in range(2)]
            try:
                threads[0].start()
                check(entered.wait(1), 'first scheduler entered step')
                threads[1].start()
            finally:
                release.set()
                for thread in threads:
                    if thread.ident is not None:
                        thread.join(2)
        check(len(results) == 2 and peak == [1], (results, peak))
        check(all(r == {'advanced': 1, 'stopped': 'max', 'step_count_grew': True} for r in results), results)


def scenario_find_options_step_records_search_and_parallel_checks_seconds():
    from services import find_options, find_search
    from test_find_options import offline, ACTION
    clock = [100.0]
    wait = find_options.wait
    with offline() as (mid, _):
        search = find_search.search_candidates
        def timed_search(*a, **k):
            result = search(*a, **k)
            clock[0] += 2.0
            return result
        def timed_wait(*a, **k):
            result = wait(*a, **k)
            clock[0] += 3.5
            return result
        with patch.object(find_search, 'search_candidates', timed_search), \
             patch.object(find_options, 'wait', timed_wait), \
             patch.object(time, 'monotonic', lambda: clock[0]), \
             patch.object(missions, '_llm', lambda *a: dict(ACTION)):
            missions.step(storage.get_mission(mid))
        row = storage.get_mission_steps(mid)[-1]
        check(row['name'] == 'find_options' and row['result_json']['status'] == 'ok', row)
        check(row['result_json']['seconds'] == {'search': 2.0, 'checks': 3.5}, row)
        check(all(isinstance(s, float) for s in row['result_json']['seconds'].values()), row)


def scenario_answers_approvals_browse_and_project_resume_wake():
    from services import projects
    actor = {'id': 'parent', 'name': 'Parent', 'role': 'parent'}
    with fresh():
        storage.add_member(actor)
        mid = make(created_by=actor['id'])
        storage.add_mission_step(mid, {'kind': 'ask', 'name': 'question',
                                      'result_json': {'question': 'Which one?'}})
        missions._close(mid, 'waiting_user')
        check(missions.answer(mid, 'This one', actor)['status'] == 'success', 'answer accepted')
        check(missions.WAKE.is_set(), 'free text answer wakes')
        missions.WAKE.clear()
        plan = planned.new_plan()
        plan['questions'] = [{'key': 'budget', 'ask': 'Budget?', 'kind': 'text'}]
        missions._close(mid, 'waiting_user', plan=plan)
        check(planned.answer_plan(mid, {'budget': '40'}, actor)['remaining'] == 0, 'interview answered')
        check(missions.WAKE.is_set(), 'interview answer wakes')
        # Exercise the public approval rail for a stored plan.
        plan.update(state='proposed', rev=1)
        missions._close(mid, 'waiting_user', plan=plan)
        missions.WAKE.clear()
        outcome = planned.approve_plan(mid, 1, actor)
        check(outcome['status'] == 'success' and missions.WAKE.is_set(), outcome)
    with fresh():
        mid = make()
        sid = storage.add_mission_step(mid, {'kind': 'browse', 'name': 'example.test', 'result_json': None})
        storage.update_mission(mid, {'status': 'browsing'})
        missions.finish_browse(mid, sid, {'outcome': 'done', 'text': 'Found it', 'turns': 0})
        check(missions.WAKE.is_set() and storage.get_mission(mid)['status'] == 'running', 'worker result wakes')
    with fresh():
        storage.add_member(actor)
        project = projects.create({'title': 'Offline project', 'owner': actor['id']}, actor)['project']
        mid = make(created_by=actor['id'], project_id=project['id'])
        check(projects.set_state(project['id'], 'paused', actor)['status'] == 'success', 'project paused')
        missions.WAKE.clear()
        check(projects.set_state(project['id'], 'active', actor)['status'] == 'success', 'project resumed')
        check(missions.WAKE.is_set() and storage.get_mission(mid)['status'] == 'running', 'unpause wakes')


def scenario_lifespan_starts_and_cancels_missions_with_push():
    from services import ha_events, library_scripts, migrations, twin_build
    tasks = {}
    class Task:
        def __init__(self):
            self.cancelled = False
        def cancel(self):
            self.cancelled = True
        def __await__(self):
            if False:
                yield
    def create_task(coro):
        tasks[coro.cr_code.co_name] = task = Task()
        coro.close()
        return task
    async def run():
        async with main.lifespan(main.app):
            check('missions_loop' in tasks and 'push_notification_loop' in tasks, 'both tasks started')
            check(not tasks['missions_loop'].cancelled, 'mission task live during lifespan')
        check(tasks['missions_loop'].cancelled and tasks['push_notification_loop'].cancelled, 'both cancelled')
    with patch.object(asyncio, 'create_task', create_task), \
         patch.object(twin_build, 'recover', lambda: None), \
         patch.object(planned, 'reconcile', lambda: None), \
         patch.object(library_scripts, 'clear_jobs', lambda: None), \
         patch.object(ha_events, 'start', lambda: None), patch.object(ha_events, 'stop', lambda: None), fresh():
        asyncio.run(run())


def scenario_work_stage_start_is_progress():
    with fresh():
        plan = planned.new_plan()
        plan.update(state='approved', rev=1, stages=[dict(
            id='work', kind='work', state='pending', title='Find options',
            goal='Find options offline', step_budget=4, rows=[])])
        mid = make(plan=plan)
        clock = time.time()
        states = []
        original = missions.step
        def observe(mission):
            row = original(mission)
            states.append((row['status'], row['step_count'], row['plan']['stages'][0]['state']))
            return row
        with patch.object(missions, 'step', observe), \
             patch.object(missions, '_llm', lambda *a: {'action': 'ask_user', 'question': 'Which option?'}), \
             patch.object(time, 'time', lambda: clock), \
             patch.object(time, 'sleep', side_effect=AssertionError('stage start must not sleep')):
            result = missions.run_until_idle()
        check(result == {'advanced': 2, 'stopped': 'idle'}, result)
        check(states == [('running', 0, 'running'), ('waiting_user', 1, 'running')], states)


def scenario_new_step_row_alone_is_progress():
    with fresh():
        make()
        calls = []
        def step(mission):
            calls.append(mission['id'])
            if len(calls) == 1:
                storage.add_mission_step(mission['id'], {'kind': 'note', 'name': 'progress'})
            else:
                storage.update_mission(mission['id'], {'status': 'waiting_user'})
            return storage.get_mission(mission['id'])
        with patch.object(missions, 'step', step):
            result = missions.run_until_idle()
        check(result == {'advanced': 2, 'stopped': 'idle'} and len(calls) == 2, result)


def scenario_stale_subject_replan_is_progress():
    with fresh():
        mid = make()
        calls = []
        def planner(*a):
            calls.append(1)
            if len(calls) == 1:
                storage.update_mission(mid, {'subject_rev': 1})
            return {'action': 'finish', 'summary': 'Done'}
        with patch.object(missions, '_llm', planner), \
             patch.object(missions, 'subject_of', lambda row: (None, None, row.get('subject_rev', 0))):
            result = missions.run_until_idle()
        check(result == {'advanced': 2, 'stopped': 'idle'} and len(calls) == 2, result)
        check(any(row['name'] == 'stale_plan' for row in storage.get_mission_steps(mid)), 'replan note kept')


def scenario_runnable_row_change_wakes_once_without_spin():
    with fresh():
        mid = make()
        clock = time.time()
        with patch.object(time, 'time', lambda: clock):
            missions._close(mid, 'running', summary='Build finished')
            check(missions.WAKE.is_set(), 'running to running change wakes')
            missions.WAKE.clear()
            missions._close(mid, 'running', summary='Build finished')
            check(not missions.WAKE.is_set(), 'identical write does not wake')
        calls, waiting, release = [], threading.Event(), threading.Event()
        wake = missions.WAKE
        class Event:
            def wait(self, timeout):
                calls.append(timeout)
                if len(calls) > 1:
                    waiting.set()
                    return release.wait(1)
                return wake.wait(timeout)
            def clear(self):
                wake.clear()
            def set(self):
                wake.set()
        def drain():
            if not calls:
                missions.wake()  # one external change during a stalled drain
            return {'advanced': 1, 'stopped': 'no_progress'}
        async def run():
            task = asyncio.create_task(main.missions_loop())
            try:
                check(await asyncio.to_thread(waiting.wait, 1), 'second rescan waits')
                check(calls == [30, 30] and runner.call_count == 2, (calls, runner.call_count))
            finally:
                missions.STOP.set()
                release.set()
                await task
        with patch.object(missions, 'WAKE', Event()), \
             patch.object(missions, 'run_until_idle', side_effect=drain) as runner:
            asyncio.run(run())


def scenario_project_browse_resume_wakes():
    from services import projects
    actor = {'id': 'parent', 'name': 'Parent', 'role': 'parent'}
    with fresh():
        storage.add_member(actor)
        project = projects.create({'title': 'Offline browse', 'owner': actor['id']}, actor)['project']
        mid = make(project_id=project['id'], created_by=actor['id'])
        storage.add_mission_step(mid, {'kind': 'browse', 'name': 'example.test',
                                     'result_json': {'outcome': 'cancelled', 'text': 'Paused'}})
        storage.update_mission(mid, {'status': 'browsing'})
        check(projects.set_state(project['id'], 'paused', actor)['status'] == 'success', 'paused browse')
        missions.WAKE.clear()
        check(projects.set_state(project['id'], 'active', actor)['status'] == 'success', 'resumed browse')
        check(storage.get_mission(mid)['status'] == 'browsing' and missions.WAKE.is_set(), 'browse unpause wakes')
        with patch.object(missions, '_llm', lambda *a: {'action': 'finish', 'summary': 'Done'}):
            result = missions.run_until_idle()
        check(result == {'advanced': 1, 'stopped': 'idle'}, result)


def scenario_max_drain_resumes_without_wait():
    with fresh():
        calls = []
        def drain():
            calls.append(1)
            if len(calls) == 1:
                return {'advanced': 200, 'stopped': 'max', 'step_count_grew': True}
            missions.STOP.set()
            return {'advanced': 0, 'stopped': 'shutdown'}
        with patch.object(missions, 'run_until_idle', drain), \
             patch.object(missions.WAKE, 'wait', side_effect=AssertionError('max must not wait')):
            asyncio.run(main.missions_loop())
        check(len(calls) == 2, calls)


def scenario_prompt_omits_timing():
    with fresh():
        mid = make()
        for name in ('find_options', 'look_up', 'ordinary_tool'):
            storage.add_mission_step(mid, dict(kind='tool', name=name, started_at=10.0, ended_at=20.0,
                result_json=dict(status='ok', kept='Useful result', seconds={'search': 2.0, 'checks': 3.5},
                                 started_at=10.0, ended_at=20.0)))
        prompt = missions._user_prompt(storage.get_mission(mid))
        check('Useful result' in prompt, prompt)
        check(all(key not in prompt for key in ('started_at', 'ended_at', 'seconds')), prompt)
        check(all('seconds' in s['result_json'] and 'started_at' in s
                  for s in storage.get_mission_steps(mid)), 'stored diagnostics preserved')


def scenario_shutdown_returns_promptly():
    from services import ha_events, library_scripts, migrations, twin_build
    from contextlib import ExitStack
    async def parked():
        await asyncio.Event().wait()
    for active in (False, True):
        with fresh(), ExitStack() as stack:
            started, waiting = threading.Event(), threading.Event()
            starts, drains = [], []
            wake, original_step, original_drain = missions.WAKE, missions.step, missions.run_until_idle
            class Event:
                def wait(self, timeout):
                    waiting.set()
                    return wake.wait(timeout)
                def set(self):
                    wake.set()
                def clear(self):
                    wake.clear()
            def once(mission):
                started.set()
                check(missions.STOP.wait(1), 'in-flight step released by lifespan STOP')
                storage.update_mission(mission['id'], {'step_count': mission['step_count'] + 1})
            def observe_step(mission):
                starts.append(missions.STOP.is_set())
                return original_step(mission)
            def drain():
                result = original_drain()
                drains.append(result)
                return result
            if active:
                make()
            for name in ('deletion_maintenance_loop', 'poll_schedule', 'push_notification_loop',
                         'ics_sync_loop', 'email_ingest_loop', 'twin_weather_loop'):
                stack.enter_context(patch.object(main, name, parked))
            for module, name in ((twin_build, 'recover'), (planned, 'reconcile'),
                                 (library_scripts, 'clear_jobs'), (ha_events, 'start'), (ha_events, 'stop')):
                stack.enter_context(patch.object(module, name, lambda: None))
            stack.enter_context(patch.object(migrations, 'run_all_migrations', parked))
            stack.enter_context(patch.object(missions, 'WAKE', Event()))
            stack.enter_context(patch.object(missions, '_step_once', once))
            stack.enter_context(patch.object(missions, 'step', observe_step))
            stack.enter_context(patch.object(missions, 'run_until_idle', drain))
            async def run():
                missions.STOP.set()  # startup must clear stale STOP on reload
                async with main.lifespan(main.app):
                    check(not missions.STOP.is_set(), 'startup clears STOP')
                    ready = started if active else waiting
                    check(await asyncio.to_thread(ready.wait, 1), 'loop reached work or idle wait')
                check(missions.STOP.is_set(), 'lifespan signals shutdown')
            begin = time.monotonic()
            asyncio.run(run())  # includes shutdown_default_executor; no test-only waiter release
            check(time.monotonic() - begin < 2, 'lifespan and executor shutdown took under 2 s')
            check(starts == ([False] if active else []), starts)
            if active:
                check(drains == [{'advanced': 1, 'stopped': 'shutdown'}], drains)
            check(original_drain() == {'advanced': 0, 'stopped': 'shutdown'}, 'STOP prevents new work')


def scenario_tick_steps_after_lifespan_shutdown():
    from contextlib import ExitStack
    from fastapi.testclient import TestClient
    from services import ha_events, library_scripts, migrations, twin_build
    async def parked():
        await asyncio.Event().wait()
    with fresh(), ExitStack() as stack:
        for name in ('deletion_maintenance_loop', 'poll_schedule', 'push_notification_loop',
                     'ics_sync_loop', 'email_ingest_loop', 'twin_weather_loop'):
            stack.enter_context(patch.object(main, name, parked))
        for module, name in ((twin_build, 'recover'), (planned, 'reconcile'),
                             (library_scripts, 'clear_jobs'), (ha_events, 'start'), (ha_events, 'stop')):
            stack.enter_context(patch.object(module, name, lambda: None))
        stack.enter_context(patch.object(migrations, 'run_all_migrations', parked))
        with TestClient(main.app):
            check(not missions.STOP.is_set(), 'lifespan is running')
        check(missions.STOP.is_set(), 'real TestClient shutdown leaves STOP set')
        mid = make()
        with patch.object(missions, '_llm', lambda *a: {'action': 'ask_user', 'question': 'Which option?'}):
            result = missions.tick()
        check(result == {'status': 'ticked', 'advanced': 1}, result)
        row = storage.get_mission(mid)
        check(row['step_count'] == 1 and row['status'] == 'waiting_user', row)
        check(missions.STOP.is_set(), 'tick did not reset lifecycle STOP')
        check(missions.run_until_idle() == {'advanced': 0, 'stopped': 'shutdown'}, 'drain still honors STOP')


def scenario_max_without_step_count_growth_waits():
    with fresh():
        mid = make()
        waiting = threading.Event()
        wake, original = missions.WAKE, missions.run_until_idle
        drains, calls, revisions = [], [], []
        class Event:
            def wait(self, timeout):
                calls.append(timeout)
                waiting.set()
                return wake.wait(timeout)
            def clear(self):
                wake.clear()
            def set(self):
                wake.set()
        def rewrite(mission):
            revisions.append(1)
            storage.update_mission(mid, {'summary': f'revision {len(revisions)}'})
            return storage.get_mission(mid)
        def drain():
            result = original(max_steps=3)
            drains.append(result)
            return result
        async def run():
            task = asyncio.create_task(main.missions_loop())
            try:
                check(await asyncio.to_thread(waiting.wait, 1), 'max without count growth reached wait')
                check(drains == [{'advanced': 3, 'stopped': 'max', 'step_count_grew': False}], drains)
                check(calls == [30], calls)
                check(storage.get_mission(mid)['step_count'] == 0, 'row-only progress never bumped step count')
            finally:
                missions.STOP.set()
                wake.set()
                await task
        with patch.object(missions, 'WAKE', Event()), patch.object(missions, 'step', rewrite), \
             patch.object(missions, 'run_until_idle', drain):
            asyncio.run(run())


if __name__ == '__main__':
    for name, scenario in list(globals().items()):
        if name.startswith('scenario_'):
            scenario()
            print(name, 'OK')
    print('test_missions_loop OK')
