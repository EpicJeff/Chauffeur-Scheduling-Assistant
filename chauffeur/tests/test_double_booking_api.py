"""Offline entry-point checks for double-booking answers and refresh caching."""
import datetime
import time
from copy import deepcopy
from unittest import mock
from harness import check
from test_double_booking import ev, PAX, SAM, KIM, LEE, DAY, solo_pair, cache_for
from services import double_booking as db, storage, maps, watchers, findings, situations, chat_actions
from models.schemas import Rule
from fastapi.testclient import TestClient
import main


def fresh():
    with storage.db_lock:
        for table in (storage.double_booking_choices_table, storage.daily_schedules_table,
                      storage.app_state_table, storage.findings_table, storage.custom_schedules_table):
            table.truncate()


def scenario_refresh_answers_and_undo():
    for shape in ('solo', 'mixed', 'shared', 'parent', 'utc'):
        fresh()
        people_a = [SAM, KIM] if shape in ('shared', 'parent') else [SAM]
        people_b = [SAM] if shape in ('solo', 'utc') else [SAM, LEE]
        original = [ev('soccer', 17, 18.5, people_a, 'Field'),
                    ev('piano', 17.25, 18, people_b, 'Studio')]
        if shape == 'utc':
            for e in original:
                e.start = (e.start + datetime.timedelta(hours=3)).astimezone(datetime.timezone.utc)
                e.end = (e.end + datetime.timedelta(hours=3)).astimezone(datetime.timezone.utc)
            check(original[0].start.date() > DAY.date(), 'evening pair crosses UTC day')
        for e in original:
            e.calendar_ids = ['cal-' + c for c in e.calendar_ids]
            e.app_config = {'driver_attendance_mode': 'stay'}
        passengers = [dict(p.model_dump(), **{}) for p in PAX]
        for p in passengers:
            p['calendar_ids'] = ['cal-' + p['id']]
        for e in original:
            storage.set_event_config(e.id, {'driver_attendance_mode': 'stay'})
        if shape == 'parent':
            original.append(ev('errand', 20, 21, ['cal-1'], 'Market', optional_decision='skip'))
        timings = []
        real_settle = db.settle
        def timed(*a, **kw):
            start = time.perf_counter()
            result = real_settle(*a, **kw)
            timings.append((time.perf_counter() - start) * 1000)
            return result
        with (
            mock.patch.object(storage, 'get_settings', return_value={
                'calendar_ids': ['cal-1', 'cal-2', 'cal-3'], 'days_to_build': 3,
                'suggested_routes_enabled': False}),
            mock.patch.object(storage, 'get_all_passengers', return_value=passengers),
            mock.patch.object(storage, 'get_all_drivers', return_value=[
                {'id': 'd1', 'name': 'Dana', 'color_code': '#123456', 'calendar_ids': ['cal-1'] if shape == 'parent' else [], 'hashtags': []},
                {'id': 'd2', 'name': 'Pat', 'color_code': '#654321', 'calendar_ids': [], 'hashtags': []}]),
            mock.patch.object(storage, 'get_all_members', return_value=[{'id': 'sam-member', 'name': 'Sam', 'role': 'parent', 'driver_id': 'd1', 'passenger_id': SAM}] if shape == 'parent' else []),
            mock.patch.object(main.calendar, 'fetch_upcoming_events', side_effect=lambda *a, **kw: deepcopy(original)),
            mock.patch.object(main.calendar, 'get_calendar_metadata', return_value={}),
            mock.patch.object(storage, 'get_event_config', return_value={'driver_attendance_mode': 'stay'}),
            mock.patch.object(maps, 'get_home_location', return_value='Offline home'),
            mock.patch.object(maps, 'prime_matrix_cache', return_value=None),
            mock.patch.object(main, 'trigger_background_refresh'),
            mock.patch.object(db, 'settle', side_effect=timed),
            mock.patch('requests.sessions.Session.request', side_effect=AssertionError('unexpected HTTP')),
        ):
            client = TestClient(main.app)
            before = main._refresh_schedule_logic_impl()
            check('error' not in before, str(before))
            check(len(before['double_bookings']) == 1, f'{shape}: {before}')
            check(all(not e['not_going'] for e in before['events']), 'defaults never mark attendance')
            if shape == 'parent':
                check(set(before['driver_events']['d1']) == {'soccer', 'piano', 'errand'}, 'defaults and ordinary skip preserve driver calendar')
            expected = 2 if shape == 'mixed' else 1
            check(len(before['assignments']) == expected, f'{shape}: initial assignments')
            check(len(before['unassigned']) == (0 if shape == 'mixed' else 1), f'{shape}: initial unassigned')
            if shape == 'utc':
                record = before['double_bookings'][0]
                check(record['date'] == DAY.date().isoformat(), 'refresh question uses household day')
                check(db.visible_records([record], before['events']), 'encoded UTC question remains visible')
                check(storage.get_cached_daily_schedule(DAY.date().isoformat())['schedule']['double_bookings'], 'local daily cache carries UTC question')
            key = before['double_bookings'][0]['key']
            response = client.post(f'/api/double-bookings/{key}/choose', json={'event_id': 'piano'})
            check(response.status_code == 200, response.text)
            check(storage.get_cached_schedule()['double_bookings'][0]['state'] == 'settled', 'cache answers immediately')
            check(storage.get_cached_daily_schedule(DAY.date().isoformat())['schedule']['double_bookings'][0]['state'] == 'settled', 'day cache answers immediately')
            after = main._refresh_schedule_logic_impl()
            check(after['double_bookings'][0]['state'] == 'settled', str(after))
            events = {e['id']: e for e in after['events']}
            check(events['soccer']['not_going'] == [SAM], f'{shape}: attendance changed')
            check('soccer' not in after['unassigned'], 'declined solo is not a coverage gap')
            if shape in ('shared', 'parent'):
                check(set(after['assignments']) >= {'soccer', 'piano'}, 'shared-only attendance change re-solves without force')
            if shape == 'parent':
                check('soccer' not in after['driver_events']['d1'] and 'piano' in after['driver_events']['d1'], 'dropped parent no longer attends soccer')
            check(client.post(f'/api/double-bookings/{key}/undo', json={}).status_code == 200, 'undo route')
            restored = main._refresh_schedule_logic_impl()
            check(restored['double_bookings'][0]['state'] == 'open', 'undo reopens')
            check(len(restored['assignments']) == expected and len(restored['unassigned']) == len(before['unassigned']), 'undo restores solve behavior')
            check(not next(e for e in restored['events'] if e['id'] == 'soccer')['not_going'], 'soccer attendance restored')
            print('settle milliseconds', shape, timings)


def scenario_routes_refuse_roles_and_bad_choices():
    fresh()
    events = solo_pair()
    records = db.find(events, PAX)
    storage.set_cached_schedule(cache_for(events, records))
    key = records[0]['key']
    client = TestClient(main.app)
    with mock.patch.object(main, 'trigger_background_refresh'):
        for role in ('child', 'helper', 'guest'):
            with mock.patch.object(main, '_acting_id', return_value='actor'), mock.patch.object(storage, 'get_member', return_value={'id': 'actor', 'role': role}):
                for action in ('choose', 'undo'):
                    response = client.post(f'/api/double-bookings/{key}/{action}', json={'event_id': 'soccer'})
                    check(response.status_code == 403, f'{role} {action}: {response.text}')
                    check(response.json()['detail'] == 'Only a parent or adult can answer this.', 'answer refusal has its own wording')
        check(client.post('/api/double-bookings/unknown/undo', json={}).status_code == 404, 'unknown key')
        check(client.post(f'/api/double-bookings/{key}/choose', json={'event_id': 'karate'}).status_code == 400, 'outside question')


def scenario_range_refresh_reconciles_under_save_lock():
    fresh()
    events = solo_pair()
    records = db.find(events, PAX)
    storage.set_cached_schedule(cache_for(events, records))
    real_settle, real_reconcile = db.settle, db.reconcile_choices
    answered = False
    def answer_after_snapshot(*args):
        nonlocal answered
        result = real_settle(*args)
        if not answered:
            answered = True
            check(db.choose(records[0]['key'], 'soccer')['status'] == 'success', 'late range answer')
        return result
    def reconcile(payload):
        check(storage.db_lock._is_owned(), 'range reconcile and save share the DB lock')
        with mock.patch('solver.matcher.solve_schedule', side_effect=AssertionError('must not solve')):
            real_reconcile(payload)
    with (
        mock.patch.object(storage, 'get_settings', return_value={
            'calendar_ids': [SAM], 'suggested_routes_enabled': False}),
        mock.patch.object(storage, 'get_all_passengers', return_value=[p.model_dump() for p in PAX]),
        mock.patch.object(storage, 'get_all_drivers', return_value=[
            {'id': 'd1', 'name': 'Dana', 'color_code': '#123456', 'calendar_ids': [], 'hashtags': []}]),
        mock.patch.object(main.calendar, 'fetch_upcoming_events', side_effect=lambda *a, **kw: deepcopy(events)),
        mock.patch.object(main.calendar, 'get_calendar_metadata', return_value={}),
        mock.patch.object(maps, 'get_home_location', return_value='Offline home'),
        mock.patch.object(maps, 'prime_matrix_cache', return_value=None),
        mock.patch.object(main, 'trigger_background_refresh'),
        mock.patch.object(db, 'settle', side_effect=answer_after_snapshot),
        mock.patch.object(db, 'reconcile_choices', side_effect=reconcile) as reconciled,
        mock.patch('requests.sessions.Session.request', side_effect=AssertionError('unexpected HTTP')),
    ):
        date = DAY.date().isoformat()
        result = main._refresh_schedule_logic_impl(date, date)
        check('error' not in result, str(result))
        check(reconciled.called, 'custom-range saves reconcile too')
        saved = storage.get_custom_schedule(date, date)['schedule']
        check(all(r['state'] == 'settled' for r in saved['double_bookings']), 'range keeps late answer')
        check(saved['double_bookings'] == result['double_bookings'], 'returned and saved questions agree')


def scenario_watcher_and_cards():
    fresh()
    events = solo_pair()
    records = db.find(events, PAX)
    storage.set_cached_schedule(cache_for(events, records, {'soccer': 'd1'}, ['piano']))
    now = DAY.replace(hour=8)
    with mock.patch.object(watchers, '_negotiate_seed') as negotiate:
        check(not watchers._unassigned_findings(now), 'false alert is suppressed')
        check(not negotiate.called, 'false alert spends no negotiation')
    storage.set_cached_schedule(cache_for(events, records, {}, ['piano']))
    with mock.patch.object(watchers, '_negotiate_seed'), mock.patch.object(watchers, '_deal_line', return_value=(None, None)), mock.patch.object(watchers._coverage, 'ladder', return_value=None):
        check(len(watchers._unassigned_findings(now)) == 1, 'real gap still alerts')
    storage.set_cached_schedule(cache_for(events, records, {'soccer': 'd1'}, ['piano']))
    found = watchers._double_booked_findings(now)
    check(len(found) == 1 and found[0].severity == 'decide', 'question appears')
    findings.reconcile(found, ['double_booked'])
    row = storage.get_finding_by_identity('double_booked:' + records[0]['key'])
    findings.resolve(row['id'], 'dismiss')
    findings.reconcile(found, ['double_booked'])
    check(storage.get_finding(row['id'])['state'] == 'dismissed', 'dismiss persists')
    findings.resolve(row['id'], 'undo')
    options = situations._options_finding(row)
    go = next(o for o in options if o['verb'] == 'go_to')
    result = situations.act('finding', row['id'], 'go_to', option_id=go['id'], actor={'id': 'parent', 'role': 'parent'})
    check(result['status'] == 'success', str(result))
    check(not watchers._double_booked_findings(now), 'answer closes question')
    stale = situations.act('finding', row['id'], 'go_to', option_id=go['id'], actor={'id': 'parent', 'role': 'parent'})
    check(stale['status'] == 'refused', 'stale situation refused')
    db.undo(records[0]['key'])
    proposal = chat_actions.create_action_proposal('choose_double_booking', 'Choose event', {'key': records[0]['key']})
    card = proposal['card']
    check(len(card['actions']) == 3, str(card))
    result = chat_actions.act_on_proposal(proposal['proposal_id'], card['actions'][1]['act'], {'id': 'parent', 'role': 'adult'})
    check(result['status'] == 'success' and result['schedule_dirty'], str(result))


def scenario_tolerance_and_raw_calendar_ids():
    events = solo_pair()
    rule = Rule(driver_id='d1', passenger_ids=[SAM], constraint_type='tolerance', tolerance_mins=120, tolerance_type='arrival')
    check(db.find(events, PAX), 'any overlap asks despite tolerance')
    check(db.settle(events, PAX, []), 'settle preserves question')
    from models.schemas import Driver
    from solver import matcher
    drivers = [Driver(id=d, name=d, color_code='#123456') for d in ('d1', 'd2')]
    assigned, unassigned, _, _ = matcher.solve_schedule(events, drivers, [rule], [], passengers=PAX)
    check(len(assigned) == 1 and len(unassigned) == 1, 'constraint 2b still bans overlap')


def scenario_argyle_uses_same_choices_and_rejects_children():
    from services import agent_tools_v2 as tools
    fresh()
    events = solo_pair()
    records = db.find(events, PAX)
    storage.set_cached_schedule(cache_for(events, records))
    args = {'person': 'Sam', 'event_name': 'Soccer', 'target_date': DAY.date().isoformat()}
    with mock.patch.object(storage, 'get_all_passengers', return_value=[p.model_dump() for p in PAX]):
        child = tools.execute_tool('settle_double_booking', args, actor={'id': 'kid', 'role': 'child'})
        check(child['status'] == 'error', str(child))
        adult = tools.execute_tool('settle_double_booking', args, actor={'id': 'parent', 'role': 'adult'})
        check(adult['status'] == 'success', str(adult))
        check(storage.get_double_booking_choices()[0]['dropped_google_id'] == 'piano', 'same occurrence choices')
        undone = tools.execute_tool('settle_double_booking', {**args, 'undo': True}, actor={'id': 'parent', 'role': 'parent'})
        check(undone['status'] == 'success' and not storage.get_double_booking_choices(), str(undone))


def scenario_raw_calendar_drop_and_privacy():
    passengers = [p.model_copy(update={'calendar_ids': ['cal-' + p.id]}) for p in PAX]
    events = [ev('soccer', 17, 18.5, ['cal-1', SAM, 'cal-2'], 'Field'),
              ev('piano', 17.25, 18, ['cal-1'], 'Studio')]
    records = db.find(events, passengers)
    from test_double_booking import choice
    db.settle(events, passengers, [choice(SAM, 'piano', 'soccer')])
    check(events[0].calendar_ids == ['cal-2'] and events[0].not_going == [SAM], 'all owned ids removed')
    check(not db.visible_records(records, [events[0].model_dump(mode='json')]), 'hidden option hides entire record')
    check(db.visible_records(records, [e.model_dump(mode='json') for e in events]), 'visible options retain record')


def scenario_a_cached_range_can_be_answered_and_undone():
    fresh()
    events = solo_pair()
    records = db.find(events, PAX)
    date = DAY.date().isoformat()
    storage.save_custom_schedule(date, date, cache_for(events, records), 'hash')
    storage.set_cached_schedule({'events': [], 'double_bookings': []})
    check(db.choose(records[0]['key'], 'soccer')['status'] == 'success', 'range question answers')
    check(storage.get_custom_schedule(date, date)['schedule']['double_bookings'][0]['state'] == 'settled', 'range cache answers immediately')
    check(db.undo(records[0]['key'])['status'] == 'success', 'range question undoes')
    check(storage.get_custom_schedule(date, date)['schedule']['double_bookings'][0]['state'] == 'open', 'range cache reopens immediately')


def scenario_chat_http_preserves_occurrence_id_case():
    fresh()
    events = solo_pair()
    events[0].id = 'Soccer_CASE'
    records = db.find(events, PAX)
    storage.set_cached_schedule(cache_for(events, records))
    proposal = chat_actions.create_action_proposal('choose_double_booking', 'Choose event', {'key': records[0]['key']})
    action = proposal['card']['actions'][0]['act']
    with (mock.patch.object(main, '_proposal_piece_visible', return_value=True),
          mock.patch.object(main, '_acting_id', return_value='parent'),
          mock.patch.object(storage, 'get_member', return_value={'id': 'parent', 'role': 'adult'}),
          mock.patch.object(main, 'trigger_background_refresh')):
        response = TestClient(main.app).post('/api/action-proposals/' + proposal['proposal_id'] + '/act',
                                             json={'act': action, 'member_id': 'parent'})
    check(response.status_code == 200 and response.json()['status'] == 'success', response.text)
    check(storage.get_cached_schedule()['double_bookings'][0]['picked'] == 'Soccer_CASE', 'case preserved')


def scenario_a_default_drop_does_not_hide_a_real_gap():
    events = [ev('piano', 17, 18, [SAM], 'Studio'),
              ev('soccer', 17.25, 19, [SAM, KIM], 'Field')]
    records = db.settle(events, PAX, [])
    cache = cache_for(events, records, {'soccer': 'd1'}, ['piano'])
    check(not db.explains_unassigned('piano', cache), 'Sam is not attending the covered shared event')



def scenario_long_chain_route_and_finding():
    fresh()
    events = [ev('a', 15, 17, [SAM], 'One'), ev('b', 16, 18, [SAM], 'Two'),
              ev('c', 17.5, 19, [SAM], 'Three'), ev('d', 18.5, 20, [SAM], 'Four')]
    records = db.find(events, PAX)
    key = records[0]['key']
    cache = cache_for(events, records)
    storage.set_cached_schedule(cache)
    date = DAY.date().isoformat()
    storage.save_cached_daily_schedule(date, cache, 'hash')
    storage.save_custom_schedule(date, date, cache, 'hash')
    found = watchers._double_booked_findings(DAY.replace(hour=8))
    findings.reconcile(found, ['double_booked'])
    row = storage.get_finding_by_identity('double_booked:' + key)
    storage.update_finding(row['id'], {'state': 'in_hand'})
    with mock.patch.object(main, 'trigger_background_refresh'):
        response = TestClient(main.app).post(f'/api/double-bookings/{key}/choose', json={'event_id': 'a'})
    check(response.status_code == 200, response.text)
    check('B is off for Sam' in response.json()['message'], 'human answer names dropped event')
    check(storage.get_finding(row['id'])['state'] == 'done', 'route closes in-hand finding')
    cached = storage.get_cached_schedule()['double_bookings']
    open_records = [r for r in cached if r['state'] == 'open']
    check(len(open_records) == 1, 'remaining conflict appears immediately')
    for schedule in (storage.get_cached_daily_schedule(date)['schedule'],
                     storage.get_custom_schedule(date, date)['schedule']):
        check(schedule['double_bookings'] == cached, 'day and range keep remaining question too')
    check({o['event_id'] for o in open_records[0]['options']} == {'c', 'd'}, 'remaining graph correct')
    again = db.settle(deepcopy(events), PAX, storage.get_double_booking_choices())
    check([r['key'] for r in again if r['state'] == 'open'] == [open_records[0]['key']], 'cached key survives solve')
    remaining_key = open_records[0]['key']
    check(db.choose(remaining_key, 'c')['status'] == 'success', 'remaining question can be answered')
    twice = db.settle(deepcopy(events), PAX, storage.get_double_booking_choices())
    check({r['key'] for r in twice} == {key, remaining_key}, 'both answer keys survive refresh')
    check(all(r['state'] == 'settled' for r in twice), 'both conflicts settled')
    db.undo(key)
    findings.reconcile(watchers._double_booked_findings(DAY.replace(hour=8)), ['double_booked'])
    check(storage.get_finding_by_identity('double_booked:' + key)['state'] == 'open', 'undo asks on next sweep')


def scenario_split_argyle_and_unassigned():
    from services import agent_tools_v2 as tools
    fresh()
    events = solo_pair()
    records = db.find(events, PAX)
    leg = events[1].model_copy(update={'id': 'piano_pickup', 'original_event_id': 'piano', 'event_type': 'pickup'})
    cache = cache_for([leg] + events, records, {'soccer': 'd1'}, ['piano_pickup'])
    storage.set_cached_schedule(cache)
    check(db.explains_unassigned('piano_pickup', cache), 'leg is explained by original question')
    with mock.patch.object(tools, '_find_member_fuzzy', return_value={'passenger_id': SAM}):
        result = tools.settle_double_booking('Sam', 'Piano', DAY.date().isoformat(), acting_member={'id': 'parent', 'role': 'parent'})
    check(result['status'] == 'success' and result['record']['picked'] == 'piano', str(result))


def scenario_hash_empty_attendance_is_unchanged():
    events = solo_pair()
    import hashlib
    before = main.hash_events(events)
    old_parts = [f"{e.id}|{e.start}|{e.end}|{e.location}|{e.title}" for e in sorted(events, key=lambda e: e.id)]
    check(before == hashlib.sha256('||'.join(old_parts).encode()).hexdigest(), 'empty attendance keeps historical hash')
    events[0].not_going = [SAM]
    check(main.hash_events(events) != before, 'answered attendance invalidates day')
    events[0].not_going = []
    check(main.hash_events(events) == before, 'empty attendance restores day hash')


def scenario_argyle_later_event_across_local_midnight():
    from services import agent_tools_v2 as tools
    fresh()
    events = [ev('late', 23.5, 25, [SAM], 'Field'),
              ev('early', 24.25, 25.5, [SAM], 'Studio')]
    records = db.find(events, PAX)
    check(len(records) == 1, 'midnight clash')
    storage.set_cached_schedule(cache_for(events, records))
    day = (DAY + datetime.timedelta(days=1)).date().isoformat()
    with mock.patch.object(tools, '_find_member_fuzzy', return_value={'passenger_id': SAM}):
        result = tools.settle_double_booking('Sam', 'Early', day, acting_member={'id': 'parent', 'role': 'parent'})
        check(result['status'] == 'success' and result['record']['picked'] == 'early', str(result))
        result = tools.settle_double_booking('Sam', 'Early', day, undo=True, acting_member={'id': 'parent', 'role': 'parent'})
        check(result['status'] == 'success' and result['record']['state'] == 'open', str(result))


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            fn()
            print('ok', name)
