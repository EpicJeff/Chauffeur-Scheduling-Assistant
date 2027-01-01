# Plan: Argyle notices the house

Design: `argyle-notices-the-house.md`. Paths are under `chauffeur/`. Every task writes its tests first and sees them fail. Implementers never commit, bump versions or touch `mind.py`, `watchers.py`, `coverage_options.py`, `situations.*` or `solver/` (another build owns them).

## Shared seams

`services/house_checks.py` (done, `tests/test_house_checks_contract.py`): `validate`, `importance`, `is_hazard`, `identity`, `can_always`, `button`, `may_ask`, `World`, `evaluate`. `evaluate` returns True / False / None; only True may ask or act. Identity ignores words, values and hours.

**Place** `{id, name, outdoor, sources: [{entity_id, kind}], signs: [entity_id], by_person}`; source kind is `presence`, `motion` or `camera`.

**Replay result** `{status: 'ready'|'frequent'|'untested', days: float, asks: [{at, until}], reason}`; `until` is null while it still holds at the end.

**Stored check** = the validated check plus `{id, source: 'argyle'|'person'|'hazard', mode: 'ask'|'always'|'off', importance_by_person, always_by, retired, replay, created_ts, changed_ts, changed_by, narrowed_from}`. `retired` is true after "Don't ask again" or Forget: the finder may never bring that identity back.

**Ask** `{id, check_id, opened_ts, state: 'open'|'answered'|'ended'|'failed', answer: 'do'|'not_now'|'always'|'never', answered_by, answered_ts, result, context: {weekday, time, home: [member ids], motion_place}}`.

## Piece 1: notices, asks, acts, remembers

**Task 1. Contract** (Claude, done).

**Task 2. Replay and places** (Codex). `services/house_replay.py`, `services/house_places.py`, `tests/test_house_replay.py`, `tests/test_house_places.py`. Pure code.

**Task 3. Watch, ask, act** (Codex). `services/house_watch.py`; `house_checks`, `house_asks`, `house_places` tables in `services/storage.py`; start/stop beside `ha_events` in `main.py`; `tests/test_house_watch.py`.
- One worker thread. Index entity to checks. Reads state from `ha_api`'s cache, never from the event. Full pass every 60 s. While Home Assistant is unreachable nothing asks or acts and no duration advances.
- `start()`, `stop()`, `tick(now)` (drives tests directly), `world(now)`, `answer(ask_id, answer, who) -> dict`, `set_mode(check_id, mode, who)`, `retire(check_id, who)`.
- One open ask per check. Opens once per episode; `not_now` is quiet until the check has been False. None neither opens nor ends one.
- Answering claims the ask under `storage.db_lock`, then acts outside the lock. A second answer is told who answered.
- Acting: fresh states, `evaluate` again without the duration, `control_rules.check`, `ha_api.call_service`, read back (60 s for covers, locks and valves, 5 s for the rest). No retry.
- Always: runs as the person in `always_by`, re-read each time; lost access, role or permission turns the check back to `ask` and says so. Recent indoor motion asks instead when the check uses `nobody_home`.
- Nothing notifies until `house_watch_started` is set. Sending goes through a `send(member, ask)` callback given by `main.py`.

**Task 4. Finding checks** (Codex). `services/house_finder.py`, `tests/test_house_finder.py`.
- `nightly(now)` once a night from the push loop; `look_again(who)`; `watch_for(text, who)`.
- Packs devices by room with kind, state and a history summary; in batches when large; no coordinates, addresses, tokens, camera pictures or calendar titles.
- The model proposes places and checks; `house_places.clean` and `house_checks.validate` decide. Rejections are counted and logged by reason.
- Hazard checks come from device classes with no model. Replays every new or changed check. May narrow, never widen an `always` check; never revives a retired identity; never changes what a person edited.

**Task 5. Routes, settings, push, tool** (Codex). `main.py`, `services/auth.py`, `services/settings_registry.py`, `services/agent_tools_v2.py`, `tests/test_house_watch_endpoints.py`, `tests/test_house_watch_tool.py`.
- `GET /api/house-watch`; `POST .../start`, `.../look`, `.../watch-for`, `.../settings`, `.../checks/{id}`, `.../checks/{id}/forget`, `.../checks/{id}/test`, `.../places/{id}`, `.../asks/{id}/answer`. Parents; the ask routes also accept an adult the setting includes. Choosing Always needs the proof `control_rules` asks for.
- Settings: `house_watch_enabled`, `house_watch_sensitivity`, `house_watch_quiet_start`, `house_watch_quiet_end`, `house_watch_adults`.
- Tool `house_watch`: list, set mode, forget, watch for, answer. Same functions as the routes; excluded from missions.

**Task 6. The page** (Gemini). `templates/components/house_learned.html`, `static/house_learned.js`, a Learned tab beside Mind in `templates/nav.html` and `templates/work.html`, Tailwind rebuild, page tests.

**Task 7. Phone card** (Codex). A `house_ask` card for Argyle home and the notification's landing place; `static/pwa_house_ask.js`, mounts and card ids; jsdom tests. Same buttons and effect lines as the notification; shows who answered and the result.

**Task 8. Land piece 1** (Claude, Codex fixes). The garage case end to end on a stand-in Home Assistant, demo data and shot, looks at phone and desktop size, `system_capabilities.md`, version, final review.

**Task 9. Real house** (Claude with the owner). Days of history available, phone locations included; what it uses for each place, the pool house camera first; the owner reviews the list, taps Start and answers one real question; time from change to notification.

## Piece 2: habits and the family's day

Contract (Claude, done): conditions `weekday {days}`, `first_drive_before {time}` and `drive_within {minutes}` in `house_checks.py`. `World.drives` is the local times the household leaves from now through the end of tomorrow; `[]` means none and `None` means not known.

**Task 10. Habits** (Codex): plain code finds what people do by hand at similar times, from Home Assistant's logbook, never counting automations or Argyle's own actions. A habit is an ordinary check with `source: 'habit'`, minor unless it is a door, garage or lock. Argyle offers each habit once in a notification, and the Learned page lists them with **Do it for me** and **No thanks**. Files: `services/house_habits.py`, `ha_api.py`, `house_finder.py`, `house_replay.py`, `house_watch.py`, `house_learned.py`, the Learned page.

**Task 11. Calendar conditions** (Codex): fill `World.drives` from the schedule, wake the watcher for it, offer both types to the finder, and say them in plain words. No titles or places leave the house. Past drives are not stored, so replay treats them as true and reports the most a check would have asked.

**Task 12. Land piece 2** (Claude).

## Reviews

Codex work is reviewed by Claude, Gemini work by Codex. Gemini does not review in this build.
