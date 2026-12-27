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

Contracts for pieces 3 to 5 are added here at the start of each piece.

## Contracts for piece 2

`chauffeur/tests/test_fun_contract.py` pins these. It is red until task 6 (service, routes) and task 7
(tool, card, router) are done.

**Idea record** (`fun_ideas` table, owned by `services/fun.py`): `id, batch, title, kind, minutes, outdoor,
why, fits, window, people, place, source, state, by, origin, plan, event_id, request_id, reactions,
created_ts, updated_ts`.
- `kind`: `home`, `nearby`, `bigger`. `origin`: `ask`, `own` (piece 3 adds `argyle`).
- `state`: `offered, spare, passed, saved, asked, planned, done, declined`. `asked` is a child's plan waiting
  on a parent; when its request is no longer open it reads as `saved`.
- Offered, spare and passed rows are purged after 30 days. Declined titles are avoided for 90 days.

**View** (what every route and the tool return): `id, batch, title, kind, minutes, minutes_label, why, fits,
place, window, people, source, check, state, mine, can_plan`.
- `place`: `None` or `{name, short_address, distance, address}`. `window`: `None` or
  `{date, start, end, label}` with `HH:MM` times. `people`: `[{id, name}]`. `source`: `None` or `{title, url}`.
- `check`: "Check opening hours before you go." for a place with no source; otherwise `''`.
- `can_plan`: `add` (parent, adult), `ask` (child whose stage may request), or `''`.
- `offered`, `spare`, `passed` and `declined` are visible only to their author. Saved, planned and done are visible to the
  household's parents, adults and children; for anyone but the author `why` and `fits` are `''`.
- An asked, planned or done idea says where people will be, so it follows the calendar's rules: it is visible (in lists and by id) only
  to its author, to the people in it, and to a viewer who may read calendar events and may see at least one person in it.
- `drafts`: `{member id: {start, minutes, people, fits, batch, position}}`, details proposed to one person and not yet confirmed. A person
  only ever sees and uses their own. `plan` and the view use the idea's own details once the draft start passes.
  The draft still identifies the idea's batch and position. Confirming a plan clears the planner's draft.

**Functions** (`viewer` is the member dict; naive local time throughout):
- `windows(people, start, end, viewer, *, now=None, minutes=60)`: free spans shared by everyone, from
  `day_range.member_days`. Waking hours 08:00 to 21:00. Timed rows block; a row with a place blocks 30
  minutes either side; all-day rows do not block. A child is busy 08:00 to 15:30 on a day
  `school.school_in_session` is true. A day a read marks `unavailable`, `hidden` or `no_calendar` gives no window.
- `suggest(viewer, *, when='now', minutes=None, who=None, setting='any', about='', now=None)` returns
  `{status, batch, ideas, message, summary, note}`. At most three ideas, one of each kind first.
- `another(idea_id, viewer)` returns `{status, idea, note}`; it uses a spare and never calls the model.
- `add_own`, `save`, `decline`, `mark_done`, `remove`, `listing(viewer, batch=None)`.
- `plan(idea_id, viewer, *, start=None, minutes=None, people=None, confirm=False)`: without `confirm` it
  writes nothing and returns `{status: 'confirm', event: {title, date, start, end, label, place, people}, action}`.
  With it, a parent or adult adds the event once (a second tap returns the same one); a child raises a request.

**Model and look-ups.** One `model_pools.call_pool_json('interactive', ...)` per ask, asking for up to eight candidates
`{title, kind, minutes, outdoor, why, place_query, event}`. No names go to the model: ages and roles only.
At most one `web.research`, only when `web_research_enabled` is on, the ask is not for home and the window is two
hours or more; it names the town, never the home address. The whole ask finishes inside 20 seconds: a late
look-up is dropped, not waited for.

**Validation** (server, after the model):
- `nearby` and `bigger` need a place from `maps.search_places`, within 15 and 90 miles, whose name shares a
  distinctive word with the query. Otherwise the idea is dropped.
- A dated event needs a source URL that the research returned, and that page, read with `web.read_page`, must
  contain the event's distinctive title words and its date. Otherwise it is dropped.
- `why` is dropped when it states a price, opening hours or a clock time.
- An idea longer than the free time, outdoors when rain is forecast, or already declined, is dropped.
- `fits` is written by the server from the free window and the forecast, never by the model.

**Without a model** `suggest` returns saved ideas that fit, with a `note` saying so, and a `batch` id: each idea gets a draft for the
asker carrying that batch, so the card and "the first one" find the same ideas. A live check writes no drafts and returns `batch: None`. Without a forecast, `fits` says nothing about weather.

**Routes** (signed-in parent, adult or child; helpers, guests and the wall get 403):
`GET /api/fun?batch=` returns `{ideas, saved, planned, web}`; `POST /api/fun/ideas`; `POST /api/fun` (own idea);
`POST /api/fun/{id}/another|save|decline|done|plan`; `DELETE /api/fun/{id}` (author, parent or adult).

**Requests.** Kind `fun_plan`, `subject_ref` the idea id. Only a parent or adult may accept; accepting adds the event. If the
calendar refuses, the request stays open and says why.

**Argyle.** Tool `fun(action, ...)`: `ideas` (default), `list`, `add`, `save`, `not_for_us`, `done`, `plan`. `idea`
takes an id, a title or a position in the last set. `plan` never adds the event; it returns the card to confirm.
Card `fun`, params `batch` and `idea` (both optional ids), title `Something fun`. With the card delivered the
reply is `summary`; without it (kitchen voice, wall, group chat) it is `message`.

## Tests for piece 1

New: `test_argyle_agree_contract.py`. Neighbours: `test_day_range.py`, `test_attached_card.py`,
`test_app_cards.py`, `test_chores.py`, `test_pwa_cards_mount.py`, `test_pwa_week_card.py`,
`test_pwa_household_cards.py`, `test_argyle_live.py`, `test_argyle_check.py`.
