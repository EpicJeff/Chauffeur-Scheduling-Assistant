"""Double-booked: ask which event, then settle the rest (docs/design/double-booked.md).

Run from chauffeur/:  python tests/test_double_booking.py
"""
import datetime

from harness import check

from models.schemas import Event, Passenger
from services import double_booking as db
from services import storage

DAY = (datetime.datetime.now() + datetime.timedelta(days=1)).replace(
    hour=0, minute=0, second=0, microsecond=0)
SAM, KIM, LEE = '1', '2', '3'
PAX = [Passenger(id=i, name=n, calendar_ids=[]) for i, n in
       ((SAM, 'Sam'), (KIM, 'Kim'), (LEE, 'Lee'))]


def ev(eid, start, end, people, place, **kw):
    def at(h):
        return DAY + datetime.timedelta(minutes=round(h * 60))
    return Event(id=eid, title=eid.title(), start=at(start), end=at(end),
                 location=place, calendar_ids=list(people),
                 source_event_ids=[f'cal::{eid}'], **kw)


def solo_pair():
    return [ev('soccer', 17, 18.5, [SAM], 'Field'), ev('piano', 17.25, 18, [SAM], 'Studio')]


def choice(person, picked, dropped):
    d = DAY.date().isoformat()
    return {'person_id': person, 'picked_google_id': picked, 'picked_date': d,
            'dropped_google_id': dropped, 'dropped_date': d, 'decided_by': 'p', 'ts': 1}


def by_id(events):
    return {e.id: e for e in events}


def cache_for(events, records, assignments=None, unassigned=(), **kw):
    return {'events': [e.model_dump(mode='json') for e in events],
            'assignments': dict(assignments or {}), 'unassigned': list(unassigned),
            'double_bookings': records, **kw}


def scenario_two_solo_events_are_one_open_question():
    recs = db.find(solo_pair(), PAX)
    check(len(recs) == 1, f'one question, got {recs}')
    r = recs[0]
    check((r['person_id'], r['person_name'], r['state']) == (SAM, 'Sam', 'open'), f'about Sam: {r}')
    check([o['event_id'] for o in r['options']] == ['soccer', 'piano'], 'options in start order')
    check(r['picked'] is None and r['not_going'] == [], 'nothing decided yet')


def scenario_what_is_not_a_double_booking():
    a = ev('soccer', 17, 18.5, [SAM], 'Field')
    for label, other in {
        'touching': ev('piano', 18.5, 19, [SAM], 'Studio'),
        'same place': ev('piano', 17.25, 18, [SAM], ' field '),
        'different people': ev('piano', 17.25, 18, [KIM], 'Studio'),
        'no place': ev('piano', 17.25, 18, [SAM], ''),
        'all day': ev('piano', 0, 23, [SAM], 'Studio', all_day=True),
        'canceled': ev('piano', 17.25, 18, [SAM], 'Studio', canceled=True),
        'skipped': ev('piano', 17.25, 18, [SAM], 'Studio', optional_decision='skip'),
        'ignored': ev('piano', 17.25, 18, [SAM], 'Studio', ignored=True),
        'away on a trip': ev('piano', 17.25, 18, [SAM], 'Studio', trip_suppressed=True),
        'a trip': ev('piano', 17.25, 18, [SAM], 'Studio', event_type='background_trip'),
        'in the inbox': ev('piano', 17.25, 18, [SAM], 'Studio', needs_triage=True),
    }.items():
        check(db.find([a, other], PAX) == [], f'{label} is not a question')


def scenario_any_real_overlap_asks():
    # Constraint 2b bans ANY overlap in different places, so even 20 minutes
    # leaves one event without a driver. It has to be a question, not an alert.
    events = [ev('soccer', 17, 18.5, [SAM], 'Field'), ev('piano', 18.17, 19, [SAM], 'Studio')]
    recs = db.find(events, PAX)
    check(len(recs) == 1 and recs[0]['state'] == 'open', f'a short overlap asks too: {recs}')


def scenario_a_default_is_not_an_answer():
    events = [ev('piano', 17, 18, [SAM], 'Studio'), ev('soccer', 17.25, 19, [SAM, KIM], 'Field')]
    db.settle(events, PAX, [])
    check(by_id(events)['soccer'].not_going == [], 'nobody said Sam is not going; it is only assumed')


def scenario_a_long_chain_still_asks_about_the_rest():
    events = [ev('a', 14, 16, [SAM], 'One'), ev('b', 15, 18, [SAM], 'Two'),
              ev('c', 17, 20, [SAM], 'Three'), ev('d', 19, 21, [SAM], 'Four')]
    recs = db.settle(events, PAX, [choice(SAM, 'a', 'b')])
    settled = [r for r in recs if r['state'] == 'settled']
    still = [r for r in recs if r['state'] == 'open']
    check(len(settled) == 1 and settled[0]['not_going'] == ['b'], f'a beats b: {recs}')
    check(len(still) == 1 and [o['event_id'] for o in still[0]['options']] == ['c', 'd'],
          f'c and d still clash, so that is its own question: {recs}')


def scenario_the_silent_drop_now_says_so():
    # Any overlap of a solo with a shared event drops the person from the
    # shared one today, even 20 minutes. So any overlap has to ask.
    events = [ev('piano', 17, 18, [SAM], 'Studio'), ev('soccer', 17.67, 19, [SAM, KIM], 'Field')]
    recs = db.settle(events, PAX, [])
    check(len(recs) == 1 and recs[0]['state'] == 'open', f'still a question: {recs}')
    check(recs[0]['assumed'] == ['soccer'], f'and it says what was assumed: {recs}')
    check(by_id(events)['soccer'].calendar_ids == [KIM], 'the schedule behaves as before')


def scenario_a_called_off_event_never_drops_anybody():
    events = [ev('piano', 17, 18, [SAM], 'Studio', canceled=True),
              ev('soccer', 17.25, 19, [SAM, KIM], 'Field')]
    check(db.settle(events, PAX, []) == [], 'no question')
    check(set(by_id(events)['soccer'].calendar_ids) == {SAM, KIM}, 'and Sam still goes to soccer')


def scenario_an_answer_takes_one_person_off_one_event():
    events = [ev('soccer', 17, 18.5, [SAM, KIM], 'Field'), ev('dance', 17.25, 18, [SAM, LEE], 'Hall')]
    recs = db.settle(events, PAX, [choice(SAM, 'dance', 'soccer')])
    e = by_id(events)
    check(e['soccer'].calendar_ids == [KIM] and e['soccer'].not_going == [SAM], 'Kim still goes')
    check(e['soccer'].optional_decision is None, 'so the ride is still planned')
    check(set(e['dance'].calendar_ids) == {SAM, LEE} and e['dance'].not_going == [], 'dance is untouched')
    r = recs[0]
    check((r['state'], r['picked'], r['not_going']) == ('settled', 'dance', ['soccer']), f'{r}')
    check(r['key'] == db.find([ev('soccer', 17, 18.5, [SAM, KIM], 'Field'),
                               ev('dance', 17.25, 18, [SAM, LEE], 'Hall')], PAX)[0]['key'],
          'the key survives the answer, so Undo finds it')


def scenario_the_answer_beats_the_old_default():
    events = [ev('piano', 17, 18, [SAM], 'Studio'), ev('soccer', 17.25, 19, [SAM, KIM], 'Field')]
    db.settle(events, PAX, [choice(SAM, 'soccer', 'piano')])
    e = by_id(events)
    check(set(e['soccer'].calendar_ids) == {SAM, KIM}, 'Sam goes to soccer')
    check(e['piano'].optional_decision == 'skip', 'nobody is left at piano: no driver needed')
    check(e['piano'].calendar_ids == [SAM] and e['piano'].not_going == [SAM], 'still drawn as Sam’s')


def scenario_an_answer_lapses_when_the_overlap_is_gone():
    events = [ev('soccer', 17, 18, [SAM], 'Field'), ev('piano', 19, 20, [SAM], 'Studio')]
    check(db.settle(events, PAX, [choice(SAM, 'soccer', 'piano')]) == [], 'nothing to ask')
    check(by_id(events)['piano'].optional_decision is None, 'and piano is on again')


def scenario_a_chain_drops_only_what_clashes():
    def chain():
        return [ev('a', 15, 17, [SAM], 'One'), ev('b', 16, 19, [SAM], 'Two'), ev('c', 18, 20, [SAM], 'Three')]
    recs = db.find(chain(), PAX)
    check(len(recs) == 1 and [o['event_id'] for o in recs[0]['options']] == ['a', 'b', 'c'], f'{recs}')
    check(recs[0]['options'][0]['conflicts_with'] == ['b'], 'a clashes with b only')
    events = chain()
    recs = db.settle(events, PAX, [choice(SAM, 'a', 'b')])
    e = by_id(events)
    check(e['b'].optional_decision == 'skip' and e['c'].optional_decision is None, 'b goes, c stays')
    check(len(recs) == 1 and recs[0]['state'] == 'settled', f'nothing left to ask: {recs}')


def scenario_choose_and_undo_round_trip():
    storage.set_cached_schedule(cache_for(solo_pair(), db.find(solo_pair(), PAX)))
    key = db.find(solo_pair(), PAX)[0]['key']
    check(db.choose('nope', 'soccer')['status'] == 'error', 'an unknown question is refused')
    check(db.choose(key, 'karate')['status'] == 'error', 'an event outside the question is refused')
    check(db.choose(key, 'soccer', 'p1')['status'] == 'success', 'an answer is kept')
    events = solo_pair()
    db.settle(events, PAX, storage.get_double_booking_choices())
    check(by_id(events)['piano'].optional_decision == 'skip', 'piano is off for Sam')
    check(db.choose(key, 'piano', 'p1')['status'] == 'success', 'answering again replaces it')
    events = solo_pair()
    db.settle(events, PAX, storage.get_double_booking_choices())
    check(by_id(events)['soccer'].optional_decision == 'skip'
          and by_id(events)['piano'].optional_decision is None, 'only the new answer counts')
    check(db.undo(key)['status'] == 'success' and storage.get_double_booking_choices() == [], 'undone')


def scenario_a_weekly_event_is_dropped_for_one_day_only():
    def week(n):
        out = [ev(f'soccer_{n}', 17, 18.5, [SAM], 'Field', recurring_event_id='soccer'),
               ev(f'piano_{n}', 17.25, 18, [SAM], 'Studio', recurring_event_id='piano')]
        for e in out:
            e.start += datetime.timedelta(days=7 * n)
            e.end += datetime.timedelta(days=7 * n)
        return out
    recs = db.find(week(0), PAX)
    storage.set_cached_schedule(cache_for(week(0), recs))
    db.choose(recs[0]['key'], 'soccer_0')
    later = week(1)
    after = db.settle(later, PAX, storage.get_double_booking_choices())
    check(after[0]['state'] == 'open' and all(e.optional_decision is None for e in later),
          'next week asks again')
    check(not storage.get_event_config('soccer') and not storage.get_event_config('piano'),
          'and no event settings were written')
    db.undo(recs[0]['key'])


def scenario_only_a_double_booking_silences_the_alert():
    events = solo_pair()
    recs = db.find(events, PAX)
    c = cache_for(events, recs, {'soccer': 'd1'}, ['piano'])
    check(db.explains_unassigned('piano', c), 'Sam is at soccer, which has a driver')
    c = cache_for(events, recs, {}, ['soccer', 'piano'])
    check(not db.explains_unassigned('piano', c), 'neither is covered: still a real gap')
    c = cache_for(events, recs, {}, ['piano'], assist_assignments={'soccer': 'c1'})
    check(db.explains_unassigned('piano', c), 'an outside hand counts as covered')
    shared = [ev('soccer', 17, 18.5, [SAM, KIM], 'Field'), ev('dance', 17.25, 18, [SAM, LEE], 'Hall')]
    c = cache_for(shared, db.find(shared, PAX), {'soccer': 'd1'}, ['dance'])
    check(not db.explains_unassigned('dance', c), 'Lee still needs that ride')
    check(not db.explains_unassigned('piano', cache_for(events, [], {'soccer': 'd1'}, ['piano'])),
          'no double-booking, no silence')


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            fn()
            print('ok', name)
