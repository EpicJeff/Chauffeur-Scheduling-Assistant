"""Regression checks for the pre-landing double-booking review."""
import datetime
import json
import pathlib
import subprocess
from copy import deepcopy
from unittest import mock
from harness import check
from test_double_booking import solo_pair, PAX, cache_for, DAY, ev, SAM
from services import double_booking as db, family_day, home_board, storage

ROOT = pathlib.Path(__file__).resolve().parents[1]

def scenario_instants():
    events = solo_pair()
    for e in events:
        e.start = e.start.replace(hour=20).astimezone(datetime.timezone.utc)
        e.end = e.start + datetime.timedelta(hours=2)
    r = db.find(events, PAX)[0]
    check('8:00 PM' in db.question_line(r), 'question uses local clock time')
    payload = [e.model_dump(mode='json') for e in events]
    check(db.visible_records([r], payload) == [r], 'Z and +00:00 must describe the same visible occurrence')
    check(r['date'] == events[0].start.astimezone().date().isoformat(), 'record uses local day')
    local = deepcopy(events)
    for e in local:
        e.start = e.start.astimezone(); e.end = e.end.astimezone()
    check(db.find(local, PAX)[0]['key'] == r['key'], 'key is stable across offsets')
    storage.set_cached_schedule(cache_for(events, [r]))
    check(db.choose(r['key'], events[0].id)['status'] == 'success', 'UTC choice succeeds')
    check(db.settle(local, PAX, storage.get_double_booking_choices())[0]['state'] == 'settled', 'choice matches local occurrence')
    check(db.undo(r['key'])['status'] == 'success', 'UTC undo succeeds')

def scenario_family_and_slice():
    events = solo_pair(); records = db.find(events, PAX)
    cache = cache_for(events, records, {'soccer':'d1'}, ['piano'], passengers=[p.model_dump() for p in PAX])
    blocks = family_day._raw_blocks(DAY.date(), cache, DAY)['blocks']
    piano = next(b for b in blocks if b.get('event_id') == 'piano')
    check(not piano['needs_driver'] and piano['double_booked'], 'family day replaces explained alarm')
    sliced = home_board._schedule_slice(DAY.date(), cache)
    check(sliced['double_bookings'] == records, 'wall timeline carries visible questions')
    check(all(set(p) == {'id','name','calendar_ids'} for p in sliced['passengers']), 'wall only gets passenger identity fields')
    cache['events'][1].update(optional_decision='skip', not_going=['1'])
    blocks = family_day._raw_blocks(DAY.date(), cache, DAY)['blocks']
    piano = next(b for b in blocks if b.get('event_id') == 'piano')
    check(piano['not_going'] and not piano['needs_driver'], 'declined event stays without alarm')

def scenario_wall_contacts_are_only_drawing_fields():
    events = solo_pair()
    outside = ev('tomorrow', 40, 41, [SAM], 'Elsewhere')
    cache = cache_for(events + [outside], db.find(events, PAX),
        assist_assignments={'piano': 'kept', 'tomorrow': 'outside'},
        assist_contacts=[dict(id=cid, name=cid.title(), relation_label='Neighbour',
                             color_code='#123456', phone='555-0100',
                             email='test@example.invalid', notes='Private note')
                         for cid in ('kept', 'outside', 'unused')])
    sliced = home_board._schedule_slice(DAY.date(), cache)
    check(sliced['assist_assignments'] == {'piano': 'kept'}, 'only kept coverage')
    check(sliced['assist_contacts'] == [{k: cache['assist_contacts'][0][k]
          for k in ('id', 'name', 'relation_label', 'color_code')}],
          'wall receives only the used contact and drawing fields')
    check(not any({'phone', 'email', 'notes'} & c.keys()
                  for c in sliced['assist_contacts']), 'no private contact fields')

def scenario_shared_rules():
    cases = json.loads((ROOT / 'tests/double_booking_cases.json').read_text())
    for c in cases:
        check(db.explains_unassigned(c['data']['events'][0]['id'], c['data']) == c['expected'], c['name'])
    subprocess.run(['node','-e', "global.window=global; require(process.argv[1]); const cases=require(process.argv[2]); for(const c of cases) require('assert').equal(DoubleBooking.explainsUnassigned(c.data.events[0],c.data),c.expected,c.name);", str(ROOT/'static/double_booking.js'), str(ROOT/'tests/double_booking_cases.json')], check=True)

def scenario_no_main_cache():
    events = solo_pair(); records = db.find(events, PAX)
    schedule = cache_for(events, records)
    storage.cache_table.truncate()
    storage.save_custom_schedule('2027-01-01', '2027-01-07', schedule, '')
    check(db.choose(records[0]['key'], 'soccer')['status'] == 'success', 'custom range answer succeeds')
    check(not storage.get_cached_schedule(), 'answer must not create a main cache')

def scenario_refresh_race():
    events = solo_pair(); record = db.find(events, PAX)[0]
    payload = cache_for(events, [deepcopy(record)], passengers=[p.model_dump() for p in PAX])
    storage.set_cached_schedule(deepcopy(payload))
    check(db.choose(record['key'], 'soccer')['status'] == 'success', 'tap while refresh holds old data')
    db.reconcile_choices(payload)
    check(payload['double_bookings'][0]['state'] == 'settled', 'late refresh keeps tap settled')

def scenario_undo_during_refresh():
    events = solo_pair(); record = db.find(events, PAX)[0]
    storage.set_cached_schedule(cache_for(events, [record]))
    check(db.choose(record['key'], 'soccer')['status'] == 'success', 'answer before refresh')
    solved = deepcopy(events)
    payload = cache_for(solved, db.settle(solved, PAX, storage.get_double_booking_choices()),
                        passengers=[p.model_dump() for p in PAX])
    check(db.undo(record['key'])['status'] == 'success', 'undo during refresh')
    before = deepcopy(payload['events'])
    with mock.patch('solver.matcher.solve_schedule', side_effect=AssertionError('must not solve')):
        db.reconcile_choices(payload)
    check(payload['double_bookings'][0]['state'] == 'open', 'late refresh preserves undo')
    check(payload['double_bookings'][0]['picked'] is None
          and payload['double_bookings'][0]['not_going'] == [], 'undo clears answer')
    check(payload['events'] == before, 'reconciliation never changes solved events')

def scenario_two_answers_during_refresh():
    events = [ev('a', 15, 17, [SAM], 'One'), ev('b', 16, 18, [SAM], 'Two'),
              ev('c', 17.5, 19, [SAM], 'Three'), ev('d', 18.5, 20, [SAM], 'Four')]
    storage.double_booking_choices_table.truncate()
    records = db.find(events, PAX)
    payload = cache_for(events, deepcopy(records), passengers=[p.model_dump() for p in PAX])
    storage.set_cached_schedule(cache_for(events, records))
    check(db.choose(records[0]['key'], 'a')['status'] == 'success', 'first answer during refresh')
    second = next(r for r in storage.get_cached_schedule()['double_bookings'] if r['state'] == 'open')
    check(db.choose(second['key'], 'c')['status'] == 'success', 'second answer during refresh')
    expected = storage.get_cached_schedule()['double_bookings']
    with mock.patch('solver.matcher.solve_schedule', side_effect=AssertionError('must not solve')):
        db.reconcile_choices(payload)
        check(payload['double_bookings'] == expected, 'refresh keeps both chained answers')
        db.reconcile_choices(payload)
    check(payload['double_bookings'] == expected, 'repeated reconciliation is stable')

if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            fn(); print('ok', name)
