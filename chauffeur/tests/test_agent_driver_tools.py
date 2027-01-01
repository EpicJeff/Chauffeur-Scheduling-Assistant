"""Tests for the PWA driver chat tools (services/agent_tools_v2.py).

get_my_route / start_route / complete_route act on the logged-in driver's
assigned events from the combined schedule cache, mirroring what the PWA's
Start Drive and Mark Completed buttons write (drive_status + telemetry).

Run from chauffeur/:  python tests/test_agent_driver_tools.py
"""
import datetime

from harness import check  # noqa: F401  (harness isolates CHAUFFEUR_DATA_DIR)

from services import storage
from services.agent_tools_v2 import complete_route, get_my_route, start_route


def seed(events_by_driver):
    """Reset drivers + combined schedule cache. events_by_driver: {driver_id: [(title, hour)]}"""
    storage.drivers_table.truncate()
    storage.drive_status_table.truncate()
    storage.clear_telemetry_events()
    events, assignments = [], {}
    today = datetime.date.today()
    for d_id, evs in events_by_driver.items():
        # add_driver truncates the schedule cache, so seed drivers first
        storage.add_driver({"id": d_id, "name": d_id.capitalize(), "color_code": "#fff"})
        for i, (title, hour) in enumerate(evs):
            ev_id = f"{d_id}_ev{i}"
            start = datetime.datetime.combine(today, datetime.time(hour, 0))
            events.append({"id": ev_id, "title": title, "location": f"{title} Field",
                           "start": start.isoformat(), "end": (start + datetime.timedelta(hours=1)).isoformat()})
            assignments[ev_id] = d_id
    storage.set_cached_schedule({"events": events, "assignments": assignments, "ghost_assignments": {}})


def scenario_get_my_route_filters_by_driver():
    seed({"mom": [("Soccer Practice", 9), ("Piano Lesson", 14)], "dad": [("Karate", 10)]})
    res = get_my_route("mom")
    check(res["status"] == "success" and len(res["events"]) == 2,
          f"mom sees exactly her two drives, got {res}")
    titles = [e["title"] for e in res["events"]]
    check(titles == ["Soccer Practice", "Piano Lesson"], f"sorted by start time, got {titles}")
    check(all(e["drive_status"] == "pending" for e in res["events"]), "fresh drives are pending")

    res_dad = get_my_route("dad")
    check(len(res_dad["events"]) == 1 and res_dad["events"][0]["title"] == "Karate",
          f"dad sees only his drive, got {res_dad}")


def scenario_start_route_marks_in_progress():
    seed({"mom": [("Soccer Practice", 9)]})
    res = start_route("mom", "soccer")
    check(res["status"] == "success" and res["event_id"] == "mom_ev0",
          f"fuzzy 'soccer' resolves mom's drive, got {res}")
    in_prog = storage.get_in_progress_drives()
    check("route_mom_ev0_1" in in_prog and "init_mom_ev0" in in_prog,
          f"leg-id family marked in progress, got {in_prog}")
    check(get_my_route("mom")["events"][0]["drive_status"] == "driving now",
          "status reads back as driving now")


def scenario_complete_route_telemetry_and_legs():
    seed({"mom": [("Soccer Practice", 9)]})
    res = complete_route("mom", "soccer practice", action="dropped off")
    check(res["status"] == "success", f"complete succeeds, got {res}")
    tel = storage.get_telemetry_events()
    check(len(tel) == 1 and tel[0]["action"] == "dropped off" and tel[0]["driver_id"] == "mom"
          and tel[0]["event_id"] == "mom_ev0", f"telemetry recorded, got {tel}")
    check("route_mom_ev0_2" in storage.get_completed_drives(), "legs marked completed")
    check(get_my_route("mom")["events"][0]["drive_status"] == "completed",
          "status reads back as completed")

    # bogus action falls back to 'completed' instead of failing mid-drive
    res2 = complete_route("mom", "soccer", action="finished up")
    check("completed" in res2["message"], f"unknown action falls back to completed, got {res2}")


def scenario_no_match_errors():
    seed({"mom": [("Soccer Practice", 9)]})
    res = start_route("dad", "soccer")
    check(res["status"] == "error" and "no assigned drives" in res["message"],
          f"driver with no drives gets a clear error, got {res}")
    res2 = complete_route("mom", "zzz quantum banquet")
    check(res2["status"] == "error" or res2.get("event_id") == "mom_ev0",
          f"nonsense name errors or falls back to only event, got {res2}")


def scenario_router_injects_driver_context():
    # No LLM call: stub the Gemma caller and verify the driver prompt + tools wiring.
    seed({"mom": [("Soccer Practice", 9)]})
    from services import agent_router
    captured = {}

    def fake_gemma(prompt, tools, system_prompt):
        captured["system"] = system_prompt
        captured["tools"] = [t["name"] for t in tools]
        return {"message": "ok", "tool_calls": []}

    orig = agent_router.call_gemma_with_fallback
    agent_router.call_gemma_with_fallback = fake_gemma
    try:
        agent_router.process_agent_request("what's my day?", source="pwa", driver_id="mom")
    finally:
        agent_router.call_gemma_with_fallback = orig

    check("DRIVER MODE" in captured["system"] and "Mom" in captured["system"],
          "driver prompt names the driver")
    check("Soccer Practice" in captured["system"], "today's drives injected into prompt")
    check({"get_my_route", "start_route", "complete_route"} <= set(captured["tools"]),
          f"driver tools exposed, got {captured['tools']}")

    # admin chat must NOT get driver tools
    agent_router.call_gemma_with_fallback = fake_gemma
    try:
        agent_router.process_agent_request("hello", source="admin")
    finally:
        agent_router.call_gemma_with_fallback = orig
    check("start_route" not in captured["tools"], "admin chat has no driver tools")


def scenario_assign_refuses_a_driver_off_the_rota():
    """Approve on a 'Assign Grandma' card runs this tool. A driver whose profile
    is switched off is not in the solver, so the override would assign nobody;
    the tool says so and names who can drive."""
    from services.agent_tools_v2 import assign_driver_to_event_fuzzy
    seed({"mom": [("Soccer Practice", 9)]})
    storage.add_driver({"id": "gran", "name": "Grandma", "color_code": "#fff", "is_disabled": True})
    today = datetime.date.today()
    start = datetime.datetime.combine(today, datetime.time(9, 0))
    storage.set_cached_schedule({"events": [{"id": "mom_ev0", "title": "Soccer Practice", "location": "Soccer Practice Field",
                                            "start": start.isoformat(), "end": (start + datetime.timedelta(hours=1)).isoformat()}],
                                 "assignments": {}, "ghost_assignments": {}})
    res = assign_driver_to_event_fuzzy("Soccer Practice", "Grandma", today.isoformat())
    check(res["status"] == "error" and "switched off" in res["message"] and "Mom" in res["message"],
          f"an off-rota driver is refused by name with the real roster: {res}")
    check(not storage.get_all_overrides() or all(o.get('driver_id') != 'gran' for o in storage.get_all_overrides()), "no dead override landed")
    ok = assign_driver_to_event_fuzzy("Soccer Practice", "Mom", today.isoformat())
    check(ok["status"] == "success", f"a driver on the rota still assigns: {ok}")


def scenario_misheard_names_still_find_the_person():
    """Speech-to-text has never met this family. It renders Celma as "Selma"
    and Vovo as "Volvo", and the old matcher was substring-only — "selma" is
    not inside "celma", so a voice command simply failed. Both tiers of the fix
    are guarded here: the sound-folding that catches a swapped letter, and the
    scored tier that catches a whole inserted one."""
    from services.agent_tools_v2 import _match_person

    roster = [{"name": n} for n in
              ("Celma", "Vovo", "Jeff", "Grandpa", "Grandma", "Lily")]

    for heard, expected in (("Selma", "Celma"), ("Volvo", "Vovo"),
                            ("Lilly", "Lily"), ("Celma", "Celma")):
        got, _ = _match_person(heard, roster)
        check(got and got["name"] == expected,
              f"{heard!r} should resolve to {expected}, got {got}")

    # The pair that must NOT be guessed at. They are 0.857 similar, so a bare
    # threshold hands over the wrong grandparent; only the margin check saves it.
    for exact in ("Grandpa", "Grandma"):
        got, _ = _match_person(exact, roster)
        check(got and got["name"] == exact, f"{exact} resolves to itself, got {got}")
    got, known = _match_person("granma or granpa", roster)
    check(got is None and "Grandpa" in known and "Grandma" in known,
          f"an ambiguous grandparent is refused and the roster named, got {got}")

    # A miss reports who DOES exist — without that the model just retries the
    # same misheard name.
    got, known = _match_person("Beyonce", roster)
    check(got is None and set(known) == {p["name"] for p in roster},
          f"unknown name lists the roster, got {known}")


def scenario_router_injects_the_family_roster():
    """The real fix for a misheard name is upstream of any matcher: give the
    model the list of people who exist and it corrects the name itself, for
    every tool that takes one. The prompt carried no roster at all."""
    seed({"mom": [("Soccer Practice", 9)]})
    storage.add_driver({"id": "celma", "name": "Celma", "color_code": "#fff"})
    from services import agent_router
    captured = {}

    def fake_gemma(prompt, tools, system_prompt):
        captured["system"] = system_prompt
        return {"message": "ok", "tool_calls": []}

    orig = agent_router.call_gemma_with_fallback
    agent_router.call_gemma_with_fallback = fake_gemma
    try:
        agent_router.process_agent_request("have Selma drive tonight", source="admin")
    finally:
        agent_router.call_gemma_with_fallback = orig

    check("Celma" in captured["system"],
          "the roster names every driver so the model can correct a mishearing")
    check("speech-to-text" in captured["system"].lower(),
          "and says WHY an unfamiliar name is probably one of them misheard")


SCENARIOS = [
    scenario_get_my_route_filters_by_driver,
    scenario_start_route_marks_in_progress,
    scenario_complete_route_telemetry_and_legs,
    scenario_no_match_errors,
    scenario_router_injects_driver_context,
    scenario_misheard_names_still_find_the_person,
    scenario_assign_refuses_a_driver_off_the_rota,
    scenario_router_injects_the_family_roster,
]


def scenario_second_review_clock():
    from unittest.mock import patch
    from services import agent_tools_v2 as tools
    day = datetime.date.today().isoformat()
    events = [{'id':str(h), 'title':'Soccer', 'start':day+f'T{h:02}:00:00'} for h in (9,18)]
    with (patch.object(tools.access, 'cached_schedule', return_value={'events':events}),
          patch.object(storage, 'get_all_drivers', return_value=[{'id':'mom','name':'Mom'}]),
          patch.object(storage, 'add_override') as write):
        for name in ('Soccer 6 p.m.', 'Soccer 6:00 p.m.', 'Soccer at 6', 'Soccer at 6:00', "6 o'clock Soccer", 'Soccer 18:00'):
            result = tools.assign_driver_to_event_fuzzy(name, 'Mom', day)
            check(result['status'] == 'success' and write.call_args.args[0]['event_id']=='18', str((name,result)))
        for extra in (dict(events[0], id='cancel', status='cancelled'), dict(events[0], id='all', all_day=True),
                      dict(events[0], id='bad', start='unreadable')):
            with patch.object(tools.access, 'cached_schedule', return_value={'events':[events[1],extra]}):
                check(tools.assign_driver_to_event_fuzzy('Soccer','Mom',day)['status']=='success', str(extra))
        with patch.object(tools.access, 'cached_schedule', return_value={'events':events+[dict(events[0],id='six',start=day+'T06:00:00')]}):
            check(tools.assign_driver_to_event_fuzzy('Soccer at 6','Mom',day)['status']=='error', 'two six oclocks require meridiem')
        with patch.object(tools.access, 'cached_schedule', return_value={'events':[dict(e,not_going_passenger_ids=['rider-1']) for e in events]}):
            check(tools.assign_driver_to_event_fuzzy('Soccer','Mom',day)['status']=='error', 'not going still counts')
        for name in ('U12 Soccer', 'Soccer 2'):
            check(tools.assign_driver_to_event_fuzzy(name,'Mom',day)['status']=='error', 'title number not time')

SCENARIOS.append(scenario_second_review_clock)


def scenario_third_review_title_numbers():
    from unittest.mock import patch
    from services import agent_tools_v2 as tools
    day = datetime.date.today().isoformat()
    def run(title, hours, name, **extra):
        events = [{'id':str(h), 'title':title, 'start':day+f'T{h:02}:00:00'} for h in hours]
        events += [dict(e, id='x'+e['id'], **extra) for e in events[-1:]] if extra else []
        if extra:
            events.pop(-2)
        with (patch.object(tools.access, 'cached_schedule', return_value={'events':events}),
              patch.object(storage, 'get_all_drivers', return_value=[{'id':'mom','name':'Mom'}]),
              patch.object(storage, 'add_override') as write):
            result = tools.assign_driver_to_event_fuzzy(name, 'Mom', day)
            return write.call_args.args[0]['event_id'] if write.called else result['message']
    check(run('Swim at 10 Oaks', (9,10), 'Swim at 10 Oaks 9 AM') == '9', 'the said clock wins over the title')
    check('Which one' in run('Swim at 10 Oaks', (9,10), 'Swim at 10 Oaks'), 'a title number settles nothing')
    check(run('Gym at 24 Hour', (9,18), 'Gym at 24 Hour 6 PM') == '18', 'title then clock')
    check(run('Soccer', (9,18), 'Soccer 6 o\u2019clock') == '18', 'curly apostrophe')
    check('Is that the one' in run('Soccer', (16,18), 'Soccer 6 PM', status='cancelled'), 'the asked-for time is cancelled')
    check(run('Soccer', (16,18), 'Soccer', status='cancelled') == '16', 'no clock, one live event')
    check(run('Soccer', (16,18), 'Soccer 4 PM', status='cancelled') == '16', 'clock fits the live event')

SCENARIOS.append(scenario_third_review_title_numbers)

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
    print(f"\n{len(SCENARIOS) - failed}/{len(SCENARIOS)} scenarios passed")
    raise SystemExit(1 if failed else 0)
