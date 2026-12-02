"""Tests for the kid evening digest (kid-support arc K1).

Load-bearing properties: the builder reuses My Day's ride resolution (calendar
binding, split-leg collapse, per-leg drivers), prep items ride the lines,
kids with nothing are omitted entirely (nothing means nothing), an unassigned
ride never alarms the kid with a missing-driver phrase, kid quiet hours gate
all kid-facing sends, and DM delivery posts one Argyle DM per child.

Run from chauffeur/:  python tests/test_kid_digest.py
"""
import datetime
from unittest import mock

from harness import check  # noqa: F401  (harness isolates CHAUFFEUR_DATA_DIR)

from services import storage, family_digest

TODAY = datetime.date.today()
TOMORROW = TODAY + datetime.timedelta(days=1)


def _reset():
    import main  # noqa: F401  (route handlers reused by the builder)
    for t in (storage.members_table, storage.passengers_table, storage.cache_table,
              storage.routines_table, storage.routine_checks_table,
              storage.prep_kits_table, storage.chat_channels_table,
              storage.chat_messages_table):
        t.truncate()
    storage.get_settings = lambda: {"calendar_ids": ["primary"]}
    storage.add_member({"id": "dadm", "name": "Dad", "role": "parent", "driver_id": "d1"})
    storage.add_member({"id": "momm", "name": "Mom", "role": "parent", "driver_id": "d2"})
    storage.add_member({"id": "kid1", "name": "Addison", "role": "child",
                        "is_child": True, "passenger_id": "p1", "avatar": "🦊"})
    storage.add_member({"id": "kid2", "name": "Ben", "role": "child",
                        "is_child": True, "passenger_id": "p2"})
    with storage.db_lock:
        storage.passengers_table.insert({"id": "p1", "name": "Addison",
                                         "calendar_ids": ["cal1"], "hashtags": []})
        storage.passengers_table.insert({"id": "p2", "name": "Ben",
                                         "calendar_ids": ["cal2"], "hashtags": []})


def _seed_cache():
    day = TOMORROW.isoformat()
    storage.set_cached_schedule({
        "events": [
            {"id": "swim", "title": "Swim Practice", "start": f"{day}T08:00:00",
             "end": f"{day}T09:00:00", "calendar_ids": ["cal1"]},
            # split event: Dad drops off, Mom picks up
            {"id": "party", "title": "Birthday Party", "start": f"{day}T14:00:00",
             "end": f"{day}T16:00:00", "calendar_ids": ["cal1"]},
            {"id": "party_dropoff", "title": "Birthday Party", "start": f"{day}T14:00:00",
             "end": f"{day}T14:10:00", "calendar_ids": ["cal1"], "event_type": "dropoff"},
            {"id": "party_pickup", "title": "Birthday Party", "start": f"{day}T16:00:00",
             "end": f"{day}T16:10:00", "calendar_ids": ["cal1"], "event_type": "pickup"},
            # unassigned ride: must appear WITHOUT a driver phrase
            {"id": "piano", "title": "Piano Lesson", "start": f"{day}T17:00:00",
             "end": f"{day}T18:00:00", "calendar_ids": ["cal1"]},
        ],
        "assignments": {"swim": "d1", "party_dropoff": "d1", "party_pickup": "d2"},
        "ghost_assignments": {},
        "matched_rules": {},
        "scheduled_errands": [],
    })
    with storage.db_lock:
        storage.prep_kits_table.insert({"id": "k1", "name": "Swim Kit", "enabled": True,
                                        "keywords": ["swim"], "items": ["Goggles", "Towel"]})


def scenario_builder_rides_and_reassurance():
    _reset()
    _seed_cache()
    import main
    with mock.patch.object(family_digest, 'weather_line', return_value="☀️ 75°"):
        digest = main._build_kid_digests()
    check(digest["label"] == "Tomorrow" and digest["weather"] == "☀️ 75°",
          "default day is tomorrow with its label + weather")
    check(list(digest["kids"].keys()) == ["kid1"],
          f"Ben has nothing tomorrow -> omitted entirely, got {list(digest['kids'])}")
    k = digest["kids"]["kid1"]
    check(k["count"] == 3, f"three rides, got {k}")
    check("8:00 AM – Swim Practice — 🚗 Dad is driving you (bring: Goggles, Towel)" == k["lines"][0],
          f"ride line: time, driver reassurance, prep items — got {k['lines'][0]}")
    check("Dad takes you, Mom brings you home" in k["lines"][1],
          f"split legs with different drivers phrase both, got {k['lines'][1]}")
    check("Piano Lesson" in k["lines"][2] and "🚗" not in k["lines"][2],
          f"unassigned ride never alarms with a driver phrase, got {k['lines'][2]}")


def scenario_the_digest_does_not_assert_a_maybe():
    """Reported from the Daily Routines wall: '7:00 PM – Girls' for an
    optional drop-in read exactly like a firm commitment. Undecided ->
    '(optional)'; skipped -> the line says so and STOPS (no driver phrase,
    no bring-list for a thing they are not attending); an explicit attend
    reads firm, unmarked."""
    _reset()
    day = TOMORROW.isoformat()
    storage.set_cached_schedule({
        "events": [
            {"id": "gym", "title": "Open Gym", "start": f"{day}T17:00:00",
             "end": f"{day}T18:00:00", "calendar_ids": ["cal1"],
             "app_config": {"is_optional": True}},
            {"id": "girls", "title": "Girls", "start": f"{day}T19:00:00",
             "end": f"{day}T20:00:00", "calendar_ids": ["cal1"],
             "app_config": {"is_optional": True}, "optional_decision": "skip"},
            {"id": "ballet", "title": "Ballet", "start": f"{day}T20:00:00",
             "end": f"{day}T21:00:00", "calendar_ids": ["cal1"],
             "app_config": {"is_optional": True}, "optional_decision": "attend"},
        ],
        "assignments": {"gym": "d1", "ballet": "d1"},
        "ghost_assignments": {}, "matched_rules": {}, "scheduled_errands": [],
    })
    import main
    with mock.patch.object(family_digest, 'weather_line', return_value=None), \
         mock.patch.object(storage, 'get_optional_decision',
                           side_effect=lambda ids, d:
                               'skip' if 'girls' in ids else
                               ('attend' if 'ballet' in ids else None)):
        digest = main._build_kid_digests()
    lines = digest["kids"]["kid1"]["lines"]
    gym = next(l for l in lines if 'Open Gym' in l)
    check('(optional)' in gym and '🚗' in gym,
          f"undecided is marked but still reassures about the driver: {gym}")
    girls = next(l for l in lines if 'Girls' in l)
    check('skipped today' in girls and '🚗' not in girls,
          f"a skipped occurrence says so and stops: {girls}")
    ballet = next(l for l in lines if 'Ballet' in l)
    check('(optional)' not in ballet and '🚗' in ballet,
          f"an explicit attend reads like any firm commitment: {ballet}")


def scenario_routine_only_kid_included():
    _reset()
    storage.set_cached_schedule({"events": [], "assignments": {}, "matched_rules": {},
                                 "scheduled_errands": []})
    storage.add_routine({"id": "rt1", "member_id": "kid2", "title": "Brush teeth",
                         "days_of_week": [], "time_of_day": None})
    import main
    with mock.patch.object(family_digest, 'weather_line', return_value=None):
        digest = main._build_kid_digests()
    check(list(digest["kids"].keys()) == ["kid2"], "routine-only kid still gets a digest")
    k = digest["kids"]["kid2"]
    check(k["lines"] == [] and k["routine_count"] == 1,
          f"no rides but the routine is visible, got {k}")


def scenario_kid_quiet_hours():
    s = {"kid_quiet_start": "20:30", "kid_quiet_end": "07:00"}
    mk = lambda h, m: datetime.datetime(2026, 8, 3, h, m)
    check(family_digest.in_kid_quiet_hours(mk(21, 0), s), "21:00 is quiet")
    check(family_digest.in_kid_quiet_hours(mk(6, 30), s), "06:30 is quiet (wraps midnight)")
    check(not family_digest.in_kid_quiet_hours(mk(7, 0), s), "07:00 ends the window")
    check(not family_digest.in_kid_quiet_hours(mk(12, 0), s), "noon is not quiet")
    check(not family_digest.in_kid_quiet_hours(mk(19, 45), s), "19:45 is before the window")
    same = {"kid_quiet_start": "08:00", "kid_quiet_end": "08:00"}
    check(not family_digest.in_kid_quiet_hours(mk(8, 0), same), "equal start/end disables")
    daytime = {"kid_quiet_start": "13:00", "kid_quiet_end": "15:00"}
    check(family_digest.in_kid_quiet_hours(mk(14, 0), daytime), "non-wrapping window works")


def scenario_dm_delivery_per_child():
    _reset()
    _seed_cache()
    import main
    from services import agent_tools_v2
    with mock.patch.object(family_digest, 'weather_line', return_value="☀️ 75°"), \
         mock.patch.object(agent_tools_v2, '_post_chat_message') as post:
        main._send_kid_digests()
    check(post.call_count == 1, "one DM per kid with content; Ben (nothing) gets none")
    channel, sender, body = post.call_args.args[:3]
    check(sender.get("id") == "argyle", "sent as Argyle")
    check(channel.get("kind") == "dm" and "kid1" in (channel.get("dm_key") or ""),
          f"posted into the kid's Argyle DM, got {channel}")
    check(body.startswith("🌙 Tomorrow, Addison!"), f"kid-tone header, got {body[:40]}")
    check("☀️ 75°" in body and "Swim Practice" in body, "weather + rides in the body")


def scenario_kiosk_endpoint_dates():
    _reset()
    _seed_cache()
    import main
    with mock.patch.object(family_digest, 'weather_line', return_value=None):
        storage.get_settings = lambda: {"calendar_ids": ["primary"],
                                        "kid_digest_cutover_time": "00:00"}
        check(main.kids_digests()["date"] == TOMORROW.isoformat(),
              "past the cutover the endpoint defaults to tomorrow")
        storage.get_settings = lambda: {"calendar_ids": ["primary"],
                                        "kid_digest_cutover_time": "23:59"}
        check(main.kids_digests()["date"] == TODAY.isoformat(),
              "before the cutover the endpoint defaults to today")
        res_today = main.kids_digests(date="today")
        check(res_today["date"] == TODAY.isoformat() and res_today["label"] == "Today",
              "?date=today builds today's board")
    try:
        main.kids_digests(date="not-a-date")
        check(False, "bad date must 400")
    except Exception as e:
        check(getattr(e, 'status_code', None) == 400, "bad date -> HTTP 400")


def scenario_kiosk_cutover_today_vs_tomorrow():
    import main
    s = {"kid_digest_cutover_time": "19:00"}
    noon = datetime.datetime.combine(TODAY, datetime.time(12, 0))
    evening = datetime.datetime.combine(TODAY, datetime.time(19, 0))
    check(main._kid_digest_default_date(now=noon, settings=s) == TODAY,
          "board shows TODAY during the day")
    check(main._kid_digest_default_date(now=evening, settings=s) == TOMORROW,
          "board flips to TOMORROW at the cutover")
    check(main._kid_digest_default_date(now=noon, settings={"kid_digest_cutover_time": "11:00"}) == TOMORROW,
          "cutover is configurable")
    check(main._kid_digest_default_date(now=noon, settings={"kid_digest_cutover_time": "junk"}) == TODAY,
          "bad setting falls back to 19:00")


def scenario_a_trip_already_under_way_does_not_keep_beginning():
    """Reported from the wall: a camp ending tomorrow announced "Camp Kesem
    begins! 🎉" to both kids.

    A background trip is cut into one event per day, and ONLY for the days
    inside the solve window — the days before it opened were never sliced at
    all. The line read the trip's shape back off those slices, so the earliest
    surviving one looked like day one, every single morning. The slice carries
    the whole trip's span now.
    """
    import main
    start = datetime.datetime.combine(TODAY - datetime.timedelta(days=3),
                                      datetime.time(10, 0))
    end = datetime.datetime.combine(TOMORROW, datetime.time(16, 0))
    ride = {'id': f'camp_slice_{TODAY.isoformat()}', 'title': 'Camp Kesem',
            'start': datetime.datetime.combine(TODAY, datetime.time(0, 0)).isoformat(),
            'end': datetime.datetime.combine(TOMORROW, datetime.time(0, 0)).isoformat(),
            'span_start': start.isoformat(), 'span_end': end.isoformat()}

    today_line = main._kid_trip_line(ride, TODAY)
    check('begins' not in today_line,
          f"a trip three days old announced itself as beginning: {today_line}")
    check('day 4 of 5' in today_line, f"wrong day count: {today_line}")
    check('Coming home' in main._kid_trip_line(ride, TOMORROW),
          "the last day is the day they come home")
    check('begins' in main._kid_trip_line(ride, start.date()),
          "the real first day still gets the fanfare")


def scenario_an_all_day_trip_does_not_come_home_a_day_late():
    """An all-day calendar event ends at midnight of the day AFTER its last
    day. Taken literally that is a trip one day too long, with a homecoming on
    a day nobody is travelling — the slices used to hide this because each was
    already clipped to its own day."""
    import main
    start = datetime.datetime.combine(TODAY, datetime.time(0, 0))
    end = datetime.datetime.combine(TODAY + datetime.timedelta(days=3),
                                    datetime.time(0, 0))
    ride = {'id': 'camp_slice_x', 'title': 'Camp Kesem',
            'start': start.isoformat(), 'end': end.isoformat(),
            'span_start': start.isoformat(), 'span_end': end.isoformat()}
    last_real_day = TODAY + datetime.timedelta(days=2)
    check('3-day' in main._kid_trip_line(ride, TODAY),
          f"got {main._kid_trip_line(ride, TODAY)}")
    check('Coming home' in main._kid_trip_line(ride, last_real_day),
          "the homecoming belongs to the last day actually away")
    check('Coming home' not in main._kid_trip_line(ride, end.date()),
          "an exclusive midnight end invented an extra day of trip")


def scenario_the_trip_span_survives_the_whole_way_to_the_kids_line():
    """END TO END, through `member_day`, because that is where three fixes in
    a row died without anyone noticing.

    `_kid_trip_line` reads its dates off the ride dict it is handed — and
    `member_day._ride()` builds that dict from a WHITELIST of keys. The trip
    span was stamped onto every slice, carried through the refresh, written to
    the cache, and then dropped one step before the only code that wanted it.
    Every unit test passed the whole time, because every one of them handed
    `_kid_trip_line` a hand-made dict shaped like a cached event rather than
    like a ride. A test that never crosses the seam cannot see a seam.
    """
    _reset()
    import main
    day = TOMORROW.isoformat()
    started = datetime.datetime.combine(TOMORROW - datetime.timedelta(days=4),
                                        datetime.time(9, 0))
    storage.set_cached_schedule({
        "events": [
            {"id": f"camp_slice_{day}", "title": "Camp Kesem",
             "event_type": "background_trip", "calendar_ids": ["cal1"],
             "start": f"{day}T00:00:00",
             "end": f"{(TOMORROW + datetime.timedelta(days=1)).isoformat()}T00:00:00",
             "span_start": started.isoformat(),
             "span_end": f"{(TOMORROW + datetime.timedelta(days=1)).isoformat()}T00:00:00"},
        ],
        "assignments": {}, "ghost_assignments": {}, "matched_rules": {},
        "scheduled_errands": [],
    })
    with mock.patch.object(family_digest, 'weather_line', return_value=None):
        digest = main._build_kid_digests()
    lines = (digest.get('kids', {}).get('kid1') or {}).get('lines') or []
    check(lines, f"the trip did not reach the kid's digest at all: {digest}")
    check('Coming home' in lines[0],
          f"five days at camp and the last day says nothing: {lines[0]!r}")
    storage.set_cached_schedule({'events': []})


def scenario_a_slice_with_no_span_claims_nothing_about_which_day_it_is():
    """The state a running install is in for the few minutes after this ships:
    every cached slice predates `span_start`. The daily fragments cannot be
    reassembled into the trip — the days before the solve window opened were
    never sliced at all — so the only honest line is the trip's name.

    Deliberately NOT inferred from where the fragments sit relative to the
    edges of the cache. That was a page of careful reasoning to bridge a
    five-minute gap (`poll_schedule` re-runs the refresh every 300s and
    rewrites the whole event payload), and the original's dates riding on the
    slice make reasoning unnecessary. Uncertainty here is transient; a wrong
    announcement is what the kid remembers.
    """
    import main
    ev = {'id': f'camp_slice_{TODAY.isoformat()}', 'title': 'Camp Kesem',
          'event_type': 'background_trip',
          'start': datetime.datetime.combine(TODAY, datetime.time(0, 0)).isoformat(),
          'end': datetime.datetime.combine(TOMORROW, datetime.time(0, 0)).isoformat()}
    storage.set_cached_schedule({'events': [ev]})
    line = main._kid_trip_line(ev, TODAY)
    for claim in ('begins', 'day 1', 'Coming home'):
        check(claim not in line,
              f"a fragment was read as a whole trip ({claim!r}): {line}")
    check('Camp Kesem' in line, f"the trip should still be named: {line}")
    storage.set_cached_schedule({'events': []})



def scenario_study_news_priority_and_absence():
    from services import study_store as ss, study_aids as sa
    import main
    _reset()
    today = datetime.date.today()
    u = ss.create_unit('kid1', 'science', 'Cells')
    m = ss.add_scan_material(u['id'], 'kid1', 'Sheet', 'Lesson')
    ss.add_card(u['id'], m['id'], 'Cell?', {'kind': 'term', 'correct': 'cell'})
    with mock.patch.object(family_digest, 'weather_line', return_value=''):
        storage.set_cached_schedule({'events': [], 'assignments': {}, 'matched_rules': {}})
        with mock.patch.object(main, '_kid_study_news', wraps=main._kid_study_news) as news:
            digest = main._build_kid_digests(include_study=True)
            check('kid1' not in digest['kids'] and news.call_count == 0, 'empty day skips study resolution and digest')
        from services import agent_tools_v2
        with mock.patch.object(agent_tools_v2, '_post_chat_message') as post:
            main._send_kid_digests()
            check(post.call_count == 0, 'new card alone sends no DM')
        storage.add_routine({'id': 'study-routine', 'member_id': 'kid1', 'title': 'Brush teeth',
                             'days_of_week': [], 'time_of_day': None})
        k = main._build_kid_digests(include_study=True)['kids']['kid1']
        check(k['lines'] == [] and k['count'] == 0, 'study does not change rides or count')
        check(k['study_line'] == '\U0001f4da 1 new flashcard in Cells', 'singular study line')
        with mock.patch.object(agent_tools_v2, '_post_chat_message') as post:
            main._send_kid_digests()
            body = post.call_args.args[2]
            check('No rides \u2014 free day!' in body, 'routine day retains free-day reassurance')
            check(body.index('free day!') < body.index('1 new flashcard in Cells'), 'study follows rides')
        from fastapi.testclient import TestClient
        with mock.patch.object(main, '_kid_study_news', side_effect=AssertionError('Kiosk must not resolve study news')):
            for date in ('tomorrow', TOMORROW.isoformat()):
                response = TestClient(main.app).get('/api/kids/digests?date=' + date)
                check(response.status_code == 200 and 'study_line' not in response.text and 'flashcard' not in response.text, 'kiosk omits study')
        more = ss.create_unit('kid1', 'math', 'Fractions')
        taught = ss.add_scan_material(more['id'], 'kid1', 'Fraction worksheet', 'Lesson')
        for i in range(2):
            ss.add_card(more['id'], taught['id'], f'Fraction {i}?', {'kind': 'term', 'correct': 'half'})
        # Neither unbound cards nor coming-up cards inflate the news count.
        ss.add_card(u['id'], None, 'Unbound?', {'kind': 'term', 'correct': 'cell'})
        coming = ss.upsert_canvas_material(u['id'], 'kid1', 'late', type='Page', title='Coming up',
            position=10, text='Later', canvas_updated=None, readable=True)[0]
        for i in range(3):
            ss.add_card(u['id'], coming['id'], f'Future {i}?', {'kind': 'term', 'correct': 'cell'})
        line = main._build_kid_digests(include_study=True)['kids']['kid1'].get('study_line')
        check('2 new flashcards in Fractions' in line, 'most new taught cards wins')
        storage.add_kid_task(dict(id='exam-study', member_id='kid1', title='Cell test', kind='test',
            status='open', due_date=TOMORROW.isoformat()))
        sa.set_test_units('exam-study', [u['id']])
        ss.save_test('exam-study', [u['id']], [], 'hash')
        line = main._build_kid_digests(include_study=True)['kids']['kid1'].get('study_line')
        check('Practice test ready for Cell test' in line, 'test wins')
        check('new flashcards' not in line, 'one study line')
        # The sender claims today's delivery before building; today must still be included.
        with mock.patch.object(storage, 'get_app_state', return_value=today.isoformat()):
            check('Practice test ready' in main._build_kid_digests(include_study=True)['kids']['kid1']['study_line'], 'sender claim does not hide news')
        with storage.db_lock:
            storage.study_tests_table.update({'built_on': (today - datetime.timedelta(days=1)).isoformat()})
            storage.study_cards_table.update({'added_on': (today - datetime.timedelta(days=1)).isoformat()})
        line = main._build_kid_digests(include_study=True)['kids']['kid1'].get('study_line')
        check(not line, 'old news absent')
    for table in (storage.study_units_table, storage.study_materials_table, storage.study_cards_table,
                  storage.study_tests_table, storage.study_test_units_table, storage.kid_tasks_table):
        table.truncate()


SCENARIOS = [
    scenario_study_news_priority_and_absence,
    scenario_the_trip_span_survives_the_whole_way_to_the_kids_line,
    scenario_a_slice_with_no_span_claims_nothing_about_which_day_it_is,
    scenario_a_trip_already_under_way_does_not_keep_beginning,
    scenario_an_all_day_trip_does_not_come_home_a_day_late,
    scenario_builder_rides_and_reassurance,
    scenario_the_digest_does_not_assert_a_maybe,
    scenario_routine_only_kid_included,
    scenario_kid_quiet_hours,
    scenario_dm_delivery_per_child,
    scenario_kiosk_endpoint_dates,
    scenario_kiosk_cutover_today_vs_tomorrow,
]

if __name__ == "__main__":
    import traceback
    failed = 0
    for fn in SCENARIOS:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception:
            failed += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
