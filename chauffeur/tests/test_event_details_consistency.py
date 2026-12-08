"""One tap, one answer, whichever surface it was tapped from.

The Family tab gave you a practice session; the Family Day card gave you a
generic event dialog for the same window; the calendar gave you neither and
sent a trip tap to the trip EDITOR. Three surfaces, three answers, and the
inconsistency was invisible from any one of them.

Worse, `_onEventTap` navigated to the trip editor for any host that had turned
`details` on -- which includes a wall panel, where the person tapping is
whoever walked past and the page they land on can rewrite the household's
holiday. `details` means "say what this is"; it was quietly also granting
"and let them change it".

Run from chauffeur/:  python tests/test_event_details_consistency.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   'templates')


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _read(*parts):
    with open(os.path.join(TPL, *parts), encoding='utf-8') as f:
        return f.read()


def _fn(src, name):
    """One function's body. The component's functions sit at column 0 and the
    PWA's are indented inside a <script>, so the indent is matched rather
    than assumed away."""
    m = re.search(r'\n(\s*)function ' + re.escape(name) + r'\s*\(', src)
    check(m, f"{name}() must exist")
    rest = src[m.end():]
    nxt = re.search(r'\n' + m.group(1) + r'(?:async )?function ', rest)
    return rest[:nxt.start()] if nxt else rest


def scenario_a_wall_cannot_walk_into_the_trip_editor():
    """The one that matters. A trip tap may leave for the editor only where a
    host explicitly says so, and `details` is not that permission."""
    cal = _read('components', 'family_calendar.html')
    tap = _fn(cal, '_onEventTap')
    check('inst.opts.tripLinks' in tap,
          "the trip link needs its own permission, not `details`")
    check(re.search(r'props\.isTrip && inst\.opts\.tripLinks', tap),
          "and it must be checked before any navigation")
    check(re.search(r'\n\s*tripLinks: false,', cal),
          "which defaults to off, so a surface has to ask for it")

    board = _read('home.html')
    mount = board[board.index('await FamilyCalendar.mount({'):][:900]
    check('tripLinks' not in mount,
          "a board card must never turn it on -- a wall is a hallway")


def scenario_the_calendar_page_keeps_it_and_its_kiosk_does_not():
    """Same page, two surfaces: one a person opened, one hung on a wall."""
    page = _read('calendar.html')
    check("tripLinks: _calUrlParams.get('kiosk') !== 'true'" in page,
          "the calendar page keeps the editor link and its kiosk gives it up, "
          "the same way it already gives up `onConfigure`")


def scenario_every_kind_answers_in_its_own_terms():
    """A practice window is not an event with a funny title, and the body of
    the dialog was the same four fields for all of them."""
    cal = _read('components', 'family_calendar.html')
    typed = _fn(cal, '_typedDetailsHtml')
    for prop, why in (('isPractice', 'a session'),
                      ('isTrip', 'a trip'),
                      ('isErrand', 'an errand')):
        check(prop in typed, f"{prop} must get {why} of its own")
    for bit in ('session_label', 'unit_title', 'unit_url', 'unit_body',
                'steps', 'progression', 'milestone'):
        check(bit in typed, f"the session must carry {bit}")
    check('id="modal-typed-container"' in cal,
          "and the dialog needs somewhere to put it")
    check('_typedDetailsHtml(props)' in cal,
          "which the dialog fills on every open")


def scenario_a_practice_window_does_not_say_its_steps_twice():
    """`description` on a practice event is the steps joined with dots, for
    surfaces that can only draw one line. Having said them properly, saying
    them again as a blob is noise."""
    cal = _read('components', 'family_calendar.html')
    check('if (props.description && !props.isPractice) {' in cal,
          "the flat description is for everything except a practice window")


def scenario_the_phone_answers_a_trip_tap_too():
    """It was the last row in the Family tab that opened nothing -- and a
    background trip is exactly the one whose meaning cannot be inferred from
    its title."""
    app = _read('app.html')
    check('function openTripSheet(' in app, "the phone needs a trip sheet")
    check('openTripSheet(' in app[app.index('if (card.isTrip) {'):][:900],
          "and the trip card must open it")
    sheet = _fn(app, 'openTripSheet')
    check('leaves their events alone' in sheet,
          "saying the same thing the wall's dialog says, in the same words")
    check('trip?event_id' not in sheet and 'location.href' not in sheet,
          "and never offering a way into the editor from a phone's read")


def scenario_a_trip_answers_with_what_it_actually_has():
    """A background trip IS an ordinary calendar event: it has attendees, a
    location, a description and a span of days. The event object carried
    three fields, because the tap used to navigate away and nothing else was
    ever read -- so the dialog said "No passengers / Not assigned / No
    location" over a trip that has all of them."""
    cal = _read('components', 'family_calendar.html')
    trip = cal[cal.index('isTrip: true,'):][:900]
    for field in ('passengers:', 'location:', 'description:', 'driverName:'):
        check(field in trip, f"a trip event must carry {field}")
    check('_tripPax(ev, data)' in trip,
          "and its attendees in the same pill shape every event uses")
    merge = _fn(cal, '_mergeTripPax')
    check('passengers' in merge,
          "every day-slice of one trip contributes its own attendees")


def scenario_an_all_day_span_says_both_ends():
    """A week-long trip said one date and "(All Day)" -- the single most
    useful fact about it left unsaid. And an all-day calendar event ends at
    midnight of the day AFTER its last day, so read literally the trip comes
    home on a day nobody is travelling."""
    cal = _read('components', 'family_calendar.html')
    body = cal[cal.index("let timeText = '';"):][:1500]
    check('setUTCDate' in body and 'getUTCHours() === 0' in body,
          "the exclusive end has to be corrected before it is shown")
    check('_spans' in body, "and a multi-day thing prints both ends")

    app = _read('app.html')
    span = _fn(app, 'tripSpanLabel')
    check('setDate(last.getDate() - 1)' in span,
          "the phone corrects it the same way")


def scenario_not_assigned_is_not_said_over_a_holiday():
    """The same false gap the practice line already retired: nothing is
    missing, the schedule simply does not plan this."""
    cal = _read('components', 'family_calendar.html')
    check("} else if (props.isTrip) {" in cal
          and "doesn't plan the travel for a trip" in cal,
          "a trip says why no driver is named, rather than 'Not assigned'")


def scenario_a_driver_on_a_trip_is_on_the_trip():
    """`calendar_ids` is passengers, and only those with a calendar. A parent
    driving the family to the coast is on the trip in every sense that
    matters -- their events get suppressed for it -- and appeared on no
    screen as being on it.

    The server's `entities` set is the authority (it is what decides the
    suppression) and it holds `driver_*` and explicitly configured attendees
    as readily as `passenger_*`. Resolving it twice is how two answers to
    "who is away" start disagreeing, so it is resolved once, server-side.
    """
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import tempfile
    os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp())
    import main
    from models.schemas import Passenger

    pax = [Passenger(id='p1', name='Lily')]
    drv = [{'id': 'd1', 'name': 'Jeff', 'color_code': '#14B8A6'}]
    mem = [{'name': 'Lily', 'color_code': '#EC4899'},
           {'name': 'Jeff', 'color_code': '#14B8A6'}]

    out = main._trip_attendee_names({'passenger_p1', 'driver_d1'}, pax, drv, mem)
    names = [a['name'] for a in out]
    check('Jeff' in names, f"the driver is on the trip, got {out}")
    check('Lily' in names, f"and so is the passenger, got {out}")
    check(next(a for a in out if a['name'] == 'Lily')['color'] == '#EC4899',
          "identity colour is the source of truth for the pill")

    # One human, two records.
    both = main._trip_attendee_names({'passenger_p1', 'driver_d1',
                                      'passenger_p1'}, pax, drv, mem)
    check(len([a for a in both if a['name'] == 'Lily']) == 1,
          f"a person on it twice is on it once, got {both}")

    # `global` is a different claim from a list of names, and putting a name
    # on a trip nobody said is going is worse than saying the claim.
    everyone = main._trip_attendee_names({'global'}, pax, drv, mem)
    check([a['name'] for a in everyone] == ['Everyone'],
          f"the whole household is said as one thing, got {everyone}")

    # An entity naming nobody this app knows resolves to nothing, rather than
    # to a pill reading "passenger_p9".
    unknown = main._trip_attendee_names({'passenger_p9'}, pax, drv, mem)
    check(unknown == [], f"an unresolvable entity is not a person, got {unknown}")


def scenario_the_surfaces_read_the_resolved_list():
    cal = _read('components', 'family_calendar.html')
    pax = _fn(cal, '_tripPax')
    check('ev.trip_attendees' in pax,
          "the dialog must prefer the resolved list")
    check('calendar_ids' in pax,
          "and keep the calendar route as the fallback for older payloads")
    check("props.isTrip ? 'Who is away'" in cal and "props.isSchool ? 'For' : 'Passengers'" in cal,
          "nobody is a passenger on a holiday")

    app = _read('app.html')
    check('tripAttendees' in app, "the phone carries it onto the card")
    sheet = _fn(app, 'openTripSheet')
    check('t.tripAttendees' in sheet and 'Who is away' in sheet,
          "and draws it under the same words the dialog uses")


def scenario_directions_stay_hidden_until_a_valid_response():
    from pwa_pure import run_node
    cal = _read('components', 'family_calendar.html')
    block = cal[cal.index("    const typedContainer = document.getElementById('modal-typed-container');"):]
    block = block[:block.index("    // Practice's own Start tap")]
    import json
    probe = r'''
const assert = require('assert/strict');
const block = BLOCK;
const classes = () => ({hidden:true, toggle(k,on){this.hidden=on;}, remove(){this.hidden=false;}});
async function run(action, {other=false, ok=true, connected=true, reject=false}={}) {
  const container = {classList:classes()};
  const directions = {isConnected:connected,hidden:true,classList:classes(),setAttribute(k,v){this[k]=v;}};
  const typed = {children:other ? [{},directions] : [directions], firstElementChild:other ? {} : directions};
  const document = {getElementById(id){return {'modal-typed-container':container,'modal-typed':typed,'modal-directions':directions}[id];}};
  let resolve;
  const fetch = () => new Promise(r=>{resolve=r;});
  const props = {}, ev = {id:'avery'}, inst = {opts:{base:''}};
  const _typedDetailsHtml = () => '<a id="modal-directions" hidden></a>';
  eval(block);
  assert.equal(container.classList.hidden, !other, 'no empty box while loading');
  resolve({ok,json:()=>reject ? Promise.reject(new Error('offline')) : Promise.resolve(action)});
  await new Promise(r=>setImmediate(r));
  const valid = ok && !reject && connected && typeof action?.url==='string' && /^https?:\/\//i.test(action.url) && typeof action.label==='string';
  assert.equal(directions.hidden,!valid);
  assert.equal(container.classList.hidden, !(other || valid));
  if (valid) {assert.equal(directions.href,action.url);assert.equal(directions['aria-label'],action.label);}
}
(async()=>{
  await run({url:'HTTPS://example.org',label:'Directions for Avery'});
  for (const action of [null,{}, {url:123,label:'Avery'}, {url:'javascript:alert(1)',label:'Avery'}, {url:'https://example.org',label:null}]) await run(action);
  await run(null,{ok:false});
  await run(null,{reject:true});
  await run({url:'https://example.org',label:'Avery'},{connected:false});
  await run(null,{other:true});
  console.log(JSON.stringify({ok:true}));
})().catch(e=>{console.error(e);process.exit(1);});
'''.replace('BLOCK', json.dumps(block))
    result = run_node(probe)
    if result is not None:
        check(result == {'ok': True}, str(result))


if __name__ == '__main__':
    scenario_a_wall_cannot_walk_into_the_trip_editor()
    scenario_the_calendar_page_keeps_it_and_its_kiosk_does_not()
    scenario_every_kind_answers_in_its_own_terms()
    scenario_a_practice_window_does_not_say_its_steps_twice()
    scenario_the_phone_answers_a_trip_tap_too()
    scenario_a_trip_answers_with_what_it_actually_has()
    scenario_an_all_day_span_says_both_ends()
    scenario_not_assigned_is_not_said_over_a_holiday()
    scenario_a_driver_on_a_trip_is_on_the_trip()
    scenario_the_surfaces_read_the_resolved_list()
    scenario_directions_stay_hidden_until_a_valid_response()
    print("test_event_details_consistency OK")
