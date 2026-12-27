# Argyle: answers that match, fun, and a character. Plan

Design: `argyle-joy-and-character.md` (approved 2026-12-26). One piece at a time, landed in order.
Implementers never commit, branch or bump. The manager bumps and writes the `system_capabilities.md`
entry before each piece's final review. The reviewer is never the maker of the work.

Live "before" set: run 2026-12-26 on 2.499.1221, 16 pass, 10 fail, 1 capture error. Beyond the hub notes it showed:
- a "my day" ask given the family card, because the model picked the scope;
- a family day with exactly one event shown as that event's card, not the day;
- "I couldn't find that event" shown above an unrelated event's card;
- the chores wall of text read aloud in full.

## Contracts for piece 1

`chauffeur/tests/test_argyle_agree_contract.py` pins these. It is red until tasks 1 and 2 are done.

**Day rows.** Every row from `day_range.member_days` and `day_range.family_days` has exactly:
`kind, start, end, all_day, title, place, meta, event_id, leg_id, time_label` (as today) plus
- `start_label`, `end_label`: the household's 12-hour words ("9:00 PM"), `''` when all day or absent;
- `state`: `'done'` or `''`;
- `ref`: `None`, or `{'type': 'program'|'routine'|'task', 'id': str}`;
- `names`: list of first names, `[]` on a member's own day.

Kinds: `drive, ride, event, session, routine, task`, sorting in that order at equal times.

**Member days.** New kinds come from `programs.practice_windows(start, end, member_id, viewer=viewer)`,
`storage.routines_for_day`, and `storage.get_kid_tasks` (open, due that day; needs the
`lists.kid_tasks` facet). They are added only for a named signed-in viewer. The house viewer (wall,
kitchen voice, no viewer) keeps today's rows, so nothing new is said aloud.
Routines appear only when the read is one day: they repeat daily and would bury a week.
A routine with no time is `all_day`. A session's `meta` is its unit title.

**Family days.** `family_days(start, end, viewer)` returns `{'scope': 'family', 'start', 'end', 'days'}`.
One row per real event per day (split legs, unrolled copies and trip slices folded, earliest start,
latest end), kind `event`, or `session` for a practice event. `names` are who it is for. `meta` is the
names, then ` · <Driver> driving` where the viewer may see assignments.
`GET /api/family/days?start&end`: same validation as the member route, parents and adults only.

**Day card.** `summaryDay` (personal) and `summaryDays` draw these rows. Row actions stay as they are today.
Range titles: `Your week` for a member, `Family week` with `scope: family`.

**Chores.** `list_chores()` adds `summary`: "22 chores open, 3 waiting for a check."
Order open, claimed, waiting; zero parts left out; the first part carries the noun. `message` is unchanged.

**Places.** Results from the `search_places` tool carry `distance` ("0.8 mi", `''` when unknown) and
`short_address` ("1234 Test Farm Road, Demo Town"), and no `distance_meters`.

**Attached cards.** `from_results(results, viewer, *, ask=None, reply=None)`:
- a whole-day ask with no person gets the family day card even with one event;
- a single-event card needs the reply to name that event when `reply` is given;
- a drive ask about someone else's single event gets that event's card.
`settle_day_card(card, results, viewer, ask)` drops `scope: family` when the only day read was the asker's own.

**Live asks.** New expectation keys: `reply_not` (list of phrases), `reply_max` (characters),
`card_not` (an app card that must not answer), `agree: true` (text and drawn card may not disagree about
being empty, or about clock times), `empty_ok` (list of phrases; when the reply has one, the card
expectations are waived).

## Tasks

| # | Piece | Work | Maker |
|---|---|---|---|
| 1 | 1 | Server: day rows, family days route, 12-hour labels, chores summary, places | Codex |
| 2 | 1 | Router: drive and day matchers, card choice, scope settle, prompt and tool text, check-mode wording | Codex |
| 3 | 1 | Cards: day and week cards on the shared read, chores states, dinner photo, projects line | Gemini |
| 4 | 1 | Live runner: new expectations and asks | Codex |
| 5 | 1 | Measure, pictures, review, land | manager |
| 6 | 2 | `services/fun.py`: records, windows, validation, plan-it, settings | Codex |
| 7 | 2 | Argyle tool and routing for fun asks, live asks | Codex |
| 8 | 2 | Fun card and the "Something fun" screen | Gemini |
| 9 | 2 | Measure, pictures, review, land | manager |
| 10 | 3 | Daily idea, joys, follow-up question, limits, settings | Codex |
| 11 | 3 | Home slot and settings screen | Gemini |
| 12 | 3 | Measure, pictures, review, land | manager |
| 13 | 4 | Three character directions as stills (owner picks) | Gemini |
| 14 | 4 | Chosen character: states, clip, budgets (owner go or no-go) | Gemini |
| 15 | 4 | Replace the orb on Argyle home, mouth from audio, fallbacks | Gemini, Codex tests |
| 16 | 4 | Measure, clips, review, land | manager |
| 17 | 5 | Look storage, routes, Argyle tool | Codex |
| 18 | 5 | Parts, editor, thumbnails | Gemini |
| 19 | 5 | Measure, pictures, final review, land | manager |

Contracts for pieces 2 to 5 are added here at the start of each piece.

## Tests for piece 1

New: `test_argyle_agree_contract.py`. Neighbours: `test_day_range.py`, `test_attached_card.py`,
`test_app_cards.py`, `test_chores.py`, `test_pwa_cards_mount.py`, `test_pwa_week_card.py`,
`test_pwa_household_cards.py`, `test_argyle_live.py`, `test_argyle_check.py`.
