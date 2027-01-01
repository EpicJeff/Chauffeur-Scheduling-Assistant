"""Argyle home's pure card logic (static/pwa_cards.js), checked by RUNNING it
under node with no document and no window (tests/pwa_pure.py).

Pinned (docs/design/argyle-home.md):
  * pwaCardMatch(text): instant questions map to catalog cards with no model
    call; fillers ("show me", "my", "what's", "please") and punctuation drop;
    a trailing today/tomorrow sets the date of day/plan_day; chores default
    to segment mine; anything else (and "chores tomorrow") is null, so it
    goes to Argyle;
  * pwaGreetingCandidates({needs, rows}, now): best first, never empty, no
    duplicates: a drive underway; waiting-on-you needs (one -> its title,
    several -> "N things are waiting on you"); a drive within three hours
    ("Leave in 40 min for ..."); the next timed thing today; the day. A drive
    row without an event id falls back to next_thing. Packing and household
    task needs do not count as waiting on you;
  * pwaRecentPush: newest first, de-duplicated by card+params (or key), at
    most max;
  * pwaCardFromQuery(search): a notification's card link -> {card, params};
    unknown cards and a missing card are null; unknown params and non-id
    values drop out.

now = 2026-12-07T15:00 local.  Missing node prints `  skip`.
Run from chauffeur/:  python tests/test_pwa_cards.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pwa_pure import pure_source, run_node  # noqa: E402

WANTED = ['pwaCardWeekday', 'pwaCardMatch', 'pwaGreetingCandidates', 'pwaRecentPush', 'pwaCardKey', 'pwaCardFromQuery']

PROBE = r"""
const NOW = new Date('2026-12-07T15:00:00');
const at = (h, m) => new Date(2026, 11, 7, h, m, 0).toISOString();
const out = {doc: typeof document !== 'undefined', win: typeof window !== 'undefined'};
out.match = {};
for (const q of ['My day', 'show me my day please', "What's on today?", 'tomorrow', 'my schedule tomorrow',
                 "who's driving", "Who's driving tomorrow?", "what's next", 'whats next', 'Chores',
                 'chores to check', 'chores tomorrow', 'the shopping list', 'groceries', 'what needs me',
                 'projects', 'rewards', 'household tasks', 'plan dinner for friday', "what's for dinner",
                 '', 'move that to 4', 'Schedule for Thursday', 'thursday', "what's on friday",
                 'drives on monday', 'dinner', 'dinner tomorrow', 'dinner thursday', 'menu',
                 'chores thursday', 'monday please', 'something fun', 'fun ideas', 'saved ideas',
                 "We're bored", 'something fun today', 'Something fun tonight, 30 minutes']) out.match[q] = pwaCardMatch(q, NOW);
out.wd = ['monday', 'Thursday', 'sunday', 'nope'].map(n => pwaCardWeekday(n, NOW));
out.weeks = {};
for (const q of ['week', 'this week', 'week ahead', 'the week ahead', 'my week', 'the week',
                 'show me my week', 'show me the week ahead please', 'next week', 'weekend', 'this weekend']) {
  out.weeks[q] = pwaCardMatch(q, new Date('2026-12-09T15:00:00'));
}
out.saturday = pwaCardMatch('weekend', new Date('2026-12-12T15:00:00'));
out.sunday = pwaCardMatch('this weekend', new Date('2026-12-13T15:00:00'));
out.mondayNext = pwaCardMatch('next week', NOW);
const drive = (h, m, h2, m2, id, title) => ({kind: 'drive', start: at(h, m), end: at(h2, m2), title,
    eventId: id, state: '', allDay: false});
const event = (h, m, h2, m2, title) => ({kind: 'event', start: at(h, m), end: at(h2, m2), title, state: '',
    allDay: false});
assert = require('assert');
assert.deepStrictEqual(pwaGreetingCandidates({rows:[{...drive(14,40,15,20,'declined','Declined'),notGoing:true}]}, NOW), pwaGreetingCandidates({}, NOW));
out.g = {
  empty: pwaGreetingCandidates({}, NOW),
  empty_null_sugg: pwaGreetingCandidates({suggestion: null}, NOW),
  live_leg: pwaGreetingCandidates({rows: [{...drive(14, 40, 15, 20, 'ev1', 'Practice'),
      legId: 'leg-return'}]}, NOW),
  soon_leg: pwaGreetingCandidates({rows: [{...drive(15, 40, 16, 0, 'ev2', 'Swim'),
      legId: 'leg-outbound'}]}, NOW),
  leg_no_event: pwaGreetingCandidates({rows: [{...drive(15, 40, 16, 0, '', 'Swim'),
      legId: 'leg-orphan'}]}, NOW),
  live: pwaGreetingCandidates({rows: [drive(14, 40, 15, 20, 'ev1', 'Practice')],
      needs: [{kind: 'review', title: 'Sam finished Recycling'}]}, NOW),
  waiting_one: pwaGreetingCandidates({needs: [{kind: 'review', title: 'Sam finished Recycling'},
      {kind: 'packing', title: 'Pack for Swim'}], rows: [drive(15, 40, 16, 0, 'ev2', 'Swim')]}, NOW),
  waiting_many: pwaGreetingCandidates({needs: [{kind: 'request', title: 'a'}, {kind: 'needs_driver', title: 'b'}]}, NOW),
  only_packing: pwaGreetingCandidates({needs: [{kind: 'packing', title: 'Pack'}, {kind: 'household_task', title: 'Bins'}]}, NOW),
  soon_long: pwaGreetingCandidates({rows: [drive(17, 10, 17, 30, 'ev3', 'Piano')]}, NOW),
  far_drive: pwaGreetingCandidates({rows: [drive(19, 0, 19, 30, 'ev4', 'Late')]}, NOW),
  no_id: pwaGreetingCandidates({rows: [drive(15, 30, 16, 0, '', 'Swim')]}, NOW),
  event_next: pwaGreetingCandidates({rows: [event(9, 0, 10, 0, 'Done already'), event(16, 0, 17, 0, 'Dentist'),
      {kind: 'event', start: at(0, 0), end: at(23, 59), title: 'Birthday', allDay: true, state: ''}]}, NOW),
  tomorrow_only: pwaGreetingCandidates({rows: [{kind: 'event', start: new Date(2026, 11, 8, 9).toISOString(),
      end: new Date(2026, 11, 8, 10).toISOString(), title: 'Tomorrow', state: '', allDay: false}]}, NOW),
  sugg_lead_full: pwaGreetingCandidates({
      rows: [drive(14, 40, 15, 20, 'ev1', 'Practice'), drive(15, 40, 16, 0, 'ev2', 'Swim'), event(16, 30, 17, 0, 'Dentist')],
      needs: [{kind: 'review', title: 'Review chore'}],
      readyBoards: [{project_id: 'p1', board_id: 'b1', title: 'Dinner options'}],
      suggestion: {id: 's1', kind: 'idea', lead: true, line: 'Saturday looks open. How about Build a fort?',
          card: {card: 'fun', params: {batch: 'bf1', idea: 'if1'}}},
  }, NOW),
  sugg_lead_before_next: pwaGreetingCandidates({
      rows: [event(16, 0, 17, 0, 'Dentist')],
      suggestion: {id: 's2', kind: 'memory', lead: true, line: '2 years ago this week: Autumn recital.', card: null},
  }, NOW),
  sugg_non_lead: pwaGreetingCandidates({
      rows: [event(16, 0, 17, 0, 'Dentist')],
      suggestion: {id: 's3', kind: 'celebration', lead: false, line: 'Pip reached a milestone.', card: null},
  }, NOW),
  sugg_non_lead_card: pwaGreetingCandidates({
      rows: [event(16, 0, 17, 0, 'Dentist')],
      suggestion: {id: 's4', kind: 'celebration', lead: false, line: 'Movie night is fully funded.',
          card: {card: 'rewards', params: {}}},
  }, NOW),
};
out.hasSuggestionInCatalog = PWA_CARD_IDS.includes('suggestion') || Object.prototype.hasOwnProperty.call(PWA_CARD_PARAMS, 'suggestion');
let r = [];
r = pwaRecentPush(r, {card: 'day', params: {date: 'today'}});
r = pwaRecentPush(r, {card: 'chores', params: {segment: 'mine'}});
r = pwaRecentPush(r, {card: 'day', params: {date: 'today'}});
r = pwaRecentPush(r, {key: 'msg:1', kind: 'chat'});
out.recent = r.map(e => e.key || pwaCardKey(e.card, e.params));
let cap = [];
for (let i = 0; i < 9; i++) cap = pwaRecentPush(cap, {key: 'k' + i}, 6);
out.cap = cap.map(e => e.key);
out.q = {};
for (const s of ['?card=drive&card_event_id=ev1&card_leg_id=l%3A2', '?view=chores&card=chores&card_segment=check',
                 '?card=weather', '?view=family', '', '?card=lists&card_list_id=%3Cscript%3E&card_x=1',
                 'card=day&card_date=tomorrow', '?card=projects&card_project_id=p1&card_board_id=b1',
                 '?card=fun&card_batch=batch-1&card_idea=idea-1']) out.q[s] = pwaCardFromQuery(s);
console.log(JSON.stringify(out));
"""

FAILS = []


def eq(label, got, want):
    if got != want:
        FAILS.append(f'{label}: got {json.dumps(got)} want {json.dumps(want)}')


def main():
    src = pure_source('pwa_cards.js', WANTED)
    out = run_node(src + PROBE)
    if out is None:
        print('  skip  node not installed')
        return 0
    eq('no document', out['doc'], False)
    eq('no window', out['win'], False)
    for q, hit in out['weeks'].items():
        start, end = ('2026-12-14', '2026-12-20') if q == 'next week' else (
            ('2026-12-12', '2026-12-13') if 'weekend' in q else ('2026-12-09', '2026-12-15'))
        eq(q, hit, {'card': 'day', 'params': {'date': start, 'through': end}})
    eq('Saturday weekend', out['saturday'],
       {'card': 'day', 'params': {'date': '2026-12-12', 'through': '2026-12-13'}})
    eq('Sunday weekend', out['sunday'], {'card': 'day', 'params': {'date': '2026-12-13'}})
    eq('Monday next week', out['mondayNext'],
       {'card': 'day', 'params': {'date': '2026-12-14', 'through': '2026-12-20'}})
    eq('projects ids', out['q']['?card=projects&card_project_id=p1&card_board_id=b1'],
       {'card': 'projects', 'params': {'project_id': 'p1', 'board_id': 'b1'}})
    eq('fun ids', out['q']['?card=fun&card_batch=batch-1&card_idea=idea-1'],
       {'card': 'fun', 'params': {'batch': 'batch-1', 'idea': 'idea-1'}})
    m = out['match']
    day = lambda d: {'card': 'day', 'params': {'date': d}}  # noqa: E731
    plan = lambda d: {'card': 'plan_day', 'params': {'date': d}}  # noqa: E731
    eq('My day', m['My day'], day('today'))
    eq('show me my day please', m['show me my day please'], day('today'))
    eq("What's on today?", m["What's on today?"], day('today'))
    eq('tomorrow', m['tomorrow'], day('tomorrow'))
    eq('my schedule tomorrow', m['my schedule tomorrow'], day('tomorrow'))
    eq("who's driving", m["who's driving"], plan('today'))
    eq("Who's driving tomorrow?", m["Who's driving tomorrow?"], plan('tomorrow'))
    eq("what's next", m["what's next"], {'card': 'next_thing', 'params': {}})
    eq('whats next', m['whats next'], {'card': 'next_thing', 'params': {}})
    eq('Chores', m['Chores'], {'card': 'chores', 'params': {'segment': 'mine'}})
    eq('chores to check', m['chores to check'], {'card': 'chores', 'params': {'segment': 'check'}})
    eq('chores tomorrow', m['chores tomorrow'], None)
    eq('the shopping list', m['the shopping list'], {'card': 'lists', 'params': {}})
    eq('groceries', m['groceries'], {'card': 'lists', 'params': {}})
    eq('what needs me', m['what needs me'], {'card': 'needs_you', 'params': {}})
    eq('projects', m['projects'], {'card': 'projects', 'params': {}})
    eq('rewards', m['rewards'], {'card': 'rewards', 'params': {}})
    eq('household tasks', m['household tasks'], {'card': 'tasks', 'params': {}})
    for q in ['something fun', 'fun ideas', 'saved ideas']:
        eq(q, m[q], {'card': 'fun', 'params': {}})
    for q in ["We're bored", 'something fun today', 'Something fun tonight, 30 minutes']:
        eq(q, m[q], None)
    for q in ['plan dinner for friday', '', 'move that to 4', 'chores thursday']:
        eq(repr(q), m[q], None)
    # now is Monday 2026-12-07: a weekday is its next date, today counting
    eq('weekdays', out['wd'], ['2026-12-07', '2026-12-10', '2026-12-13', None])
    eq('Schedule for Thursday', m['Schedule for Thursday'], day('2026-12-10'))
    eq('thursday', m['thursday'], day('2026-12-10'))
    eq('monday please', m['monday please'], day('2026-12-07'))
    eq("what's on friday", m["what's on friday"], day('2026-12-11'))
    eq('drives on monday', m['drives on monday'], plan('2026-12-07'))
    meal = lambda d: {'card': 'meal', 'params': {'date': d}}  # noqa: E731
    eq("what's for dinner", m["what's for dinner"], meal('today'))
    eq('dinner', m['dinner'], meal('today'))
    eq('menu', m['menu'], meal('today'))
    eq('dinner tomorrow', m['dinner tomorrow'], meal('tomorrow'))
    eq('dinner thursday', m['dinner thursday'], meal('2026-12-10'))

    g = out['g']
    cards = lambda k: [[c['card'], c['params']] for c in g[k]]  # noqa: E731
    eq('empty', g['empty'], [{'card': 'day', 'params': {'date': 'today'}, 'why': 'Your day'}])
    eq('live', cards('live')[:2], [['drive', {'event_id': 'ev1'}], ['needs_you', {}]])
    eq('live why', g['live'][0]['why'], "You're on the road to Practice")
    eq('live leg', cards('live_leg')[0], ['drive', {'event_id': 'ev1', 'leg_id': 'leg-return'}])
    eq('soon leg', cards('soon_leg')[0], ['drive', {'event_id': 'ev2', 'leg_id': 'leg-outbound'}])
    eq('leg without event', cards('leg_no_event'), [['next_thing', {}], ['day', {'date': 'today'}]])
    eq('waiting_one', cards('waiting_one')[:3],
       [['needs_you', {}], ['drive', {'event_id': 'ev2'}], ['day', {'date': 'today'}]])
    eq('waiting_one why', g['waiting_one'][0]['why'], 'Sam finished Recycling')
    eq('waiting_one drive why', g['waiting_one'][1]['why'], 'Leave in 40 min for Swim')
    eq('waiting_many why', g['waiting_many'][0]['why'], '2 things are waiting on you')
    eq('only_packing', cards('only_packing'), [['day', {'date': 'today'}]])
    eq('soon_long why', g['soon_long'][0]['why'], 'Leave in 2 h 10 min for Piano')
    eq('far_drive', cards('far_drive'), [['next_thing', {}], ['day', {'date': 'today'}]])
    eq('no_id', cards('no_id'), [['next_thing', {}], ['day', {'date': 'today'}]])
    eq('event_next', g['event_next'][0], {'card': 'next_thing', 'params': {}, 'why': 'Next: Dentist'})
    eq('tomorrow_only', cards('tomorrow_only'), [['day', {'date': 'today'}]])
    eq('null suggestion unchanged', g['empty_null_sugg'], g['empty'])
    eq('suggestion not in catalog', out['hasSuggestionInCatalog'], False)
    eq('sugg_lead_full order', cards('sugg_lead_full'), [
        ['drive', {'event_id': 'ev1'}],
        ['projects', {'project_id': 'p1', 'board_id': 'b1'}],
        ['needs_you', {}],
        ['drive', {'event_id': 'ev2'}],
        ['fun', {'batch': 'bf1', 'idea': 'if1'}],
        ['day', {'date': 'today'}],
    ])
    eq('sugg_lead_full why', g['sugg_lead_full'][4]['why'], 'Saturday looks open. How about Build a fort?')
    eq('sugg_lead_full carries suggestion', g['sugg_lead_full'][4]['suggestion']['id'], 's1')
    eq('sugg_lead_before_next order', cards('sugg_lead_before_next'), [
        ['suggestion', {'id': 's2'}],
        ['next_thing', {}],
        ['day', {'date': 'today'}],
    ])
    eq('sugg_lead_before_next why', g['sugg_lead_before_next'][0]['why'], '2 years ago this week: Autumn recital.')
    eq('sugg_lead_before_next carries suggestion', g['sugg_lead_before_next'][0]['suggestion']['kind'], 'memory')
    eq('sugg_non_lead order', cards('sugg_non_lead'), [
        ['next_thing', {}],
        ['suggestion', {'id': 's3'}],
        ['day', {'date': 'today'}],
    ])
    eq('sugg_non_lead why', g['sugg_non_lead'][1]['why'], 'Pip reached a milestone.')
    eq('sugg_non_lead_card order', cards('sugg_non_lead_card'), [
        ['next_thing', {}],
        ['rewards', {}],
        ['day', {'date': 'today'}],
    ])
    eq('sugg_non_lead_card carries suggestion', g['sugg_non_lead_card'][1]['suggestion']['id'], 's4')

    eq('recent', out['recent'], ['msg:1', 'day|date=today', 'chores|segment=mine'])
    eq('cap', out['cap'], ['k8', 'k7', 'k6', 'k5', 'k4', 'k3'])

    q = out['q']
    eq('query drive', q['?card=drive&card_event_id=ev1&card_leg_id=l%3A2'],
       {'card': 'drive', 'params': {'event_id': 'ev1', 'leg_id': 'l:2'}})
    eq('query chores', q['?view=chores&card=chores&card_segment=check'],
       {'card': 'chores', 'params': {'segment': 'check'}})
    eq('query unknown', q['?card=weather'], None)
    eq('query none', q['?view=family'], None)
    eq('query empty', q[''], None)
    eq('query markup', q['?card=lists&card_list_id=%3Cscript%3E&card_x=1'], {'card': 'lists', 'params': {}})
    eq('query bare', q['card=day&card_date=tomorrow'], {'card': 'day', 'params': {'date': 'tomorrow'}})

    for f in FAILS:
        print('  FAIL ', f)
    if not FAILS:
        print('  ok    pwa_cards pure contract')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
