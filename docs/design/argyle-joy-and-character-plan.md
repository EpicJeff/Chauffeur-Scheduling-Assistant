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
| 18 | 5 | Parts: colours, finishes, eyes, hats, glasses, scarves | Gemini |
| 20 | 5 | Editor with live preview and thumbnails, own look on home, household look on the wall | Gemini |
| 19 | 5 | Measure, pictures, final review, land | manager |

Contracts for pieces 4 and 5 are added here at the start of each piece.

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

## Contracts for piece 3

`chauffeur/tests/test_fun_offers_contract.py` pins these. It is red until task 10 is done.

**One offer for the household.** `services/fun_offers.py` owns it. State lives in one `app_state` row, `fun_offers`: the day last
looked, the offers made (id, kind, subject, time), the current offer, the last offered activity kind, and per person what was shown, led and dismissed.
Naive local time throughout. No storage lock is held across a model or network call.

`daily(now=None)` runs from the 300 second loop. It does nothing before 07:00 or after 21:00, or when it already looked today
(the day is marked first, so a failure is not retried until tomorrow). Then it makes at most one offer, unless:
- ideas are switched off, an offer is still current, or this week's limit (offers made in the last 7 days) is reached;
- any household status is active today;
- today is packed: six or more timed calendar rows across the household, one per event;
- someone said "Not for us" in the last three days.
It returns the new offer's kind or `None`, and logs no reason.

Kinds: `celebration`, `idea`, `memory`. The kind shown longest ago goes first (never shown counts as longest; ties in that order). When a
kind has nothing, the next is tried. At most one model call a day.
- **Idea.** A shared free window of two hours or more in the next seven days, at least two hours from now, for at least two people
  including a grown-up. The biggest group wins, then the earliest day. The window's own day must also not be packed or have a status.
  The offer prompt asks for the best fit first and a mix of activity kinds. The server tries model order, deferring candidates of the last
  offered activity kind. Look-ups and validation follow piece 2, with no calendar titles sent to the model. The idea row has
  `origin: 'argyle'`, `by: 'argyle'`, state `offered`. One idea, no spares.
- **Memory.** One photo from an event chat, posted within three days either side of today's date in an earlier year. Photos only, no clips,
  never the same photo twice.
- **Celebration**, from the last seven days, each once: a household project marked done (never a body goal, never a narrower audience);
  a milestone `programs.celebrations` already clears for shared screens; a family goal now fully funded and not yet
  granted. The goal must be offered in the rewards store. A goal's words never name a child or an amount.

An offer ends when its window starts, when it is acted on, or after three days. An idea nobody took becomes `passed`.

**Who sees it.** Parents and adults, on Argyle home only. An idea is visible while offered only to a grown-up who may read
calendar events and may see everyone in it; the view gives them `why` and `fits`, and `mine` is false. Once saved it is an ordinary
shared idea: `why` stays, `fits` goes. A memory needs both chat access and the photo route's scope, checked at each read. A celebration's
record is checked again at each read, and funded goals also require the viewer's `rewards` scope. Anyone who may see an offered idea may
plan, save or decline it. A decline ends it for the household.

`suggestion(viewer, now=None)` returns `None` or exactly
`{id, kind, line, lead, title, text, card, image, open, choices}`:
- `kind`: `idea`, `memory`, `celebration`, `followup`;
- `line`: the sentence for the greeting. An idea names its window's day as Today or Tomorrow when applicable, and uses Next plus the weekday
  from seven days ahead. `title` and `text` are what the card says ('' when `card` draws itself).
- `card`: `None` or `{card, params}` (`fun` with `batch` and `idea`; `projects`; `rewards`);
- `image`: `None` or a relative media address. `open`: `None` or `{channel_id, message_id}`;
- `choices`: `[]`, or for a follow-up `[{id: 'loved', label: 'Loved it'}, {id: 'fine', label: 'Fine'}, {id: 'not_again', label: 'Not again'}]`;
- `lead`: true for the first ten minutes after this person first sees this offer, then false.
Nothing is returned while ideas are off or a status is active today; a memory also needs memories on.
`POST /api/me/argyle_home/open` returns it as `suggestion`, so opening adds no request. A failure there gives `None`, never an error.
`dismiss(offer_id, viewer)`, `POST /api/fun/offers/{id}/dismiss`, hides it for that person only.

**Afterwards.** Once a planned idea's end has passed (and its event is still on the calendar when that day can be read), its author and the
people in it are asked, grown-ups only, on the first day they open home within three days. It takes the slot before any
offer and does not count toward the limit. After that day it is not asked again. Plans whose stored end is more than 14 days past
are skipped before reading the calendar. `fun.after(idea_id, viewer, answer)`,
`POST /api/fun/{id}/after` with `{answer}`: stores the reaction and marks the idea done, which ends the question for everyone.
`loved` counts as liked, `not_again` as a title to avoid for 90 days, and neither starts the three quiet days.

**Settings.** `fun_offers_enabled` (true), `fun_offers_per_week` (2, from 1 to 7), `fun_memories_enabled` (true). On the Mind settings page, and for a
parent at the foot of the phone's Something fun screen.

**Home.** The suggestion comes behind a live drive, anything that needs you, ready boards and a drive leaving soon. While `lead` is true it sits
before the next thing and its `line` replaces the day summary; afterwards it sits after the next thing, before the day.
Memory, celebration and follow-up are drawn by one small surface in `pwa_fun.js`; an idea uses the `fun` card.
The app authenticates relative photo URLs. A suggested idea opens its plan only on request, including in the raised sheet and after returning
to the summary. An answered follow-up or a saved, declined
or planned idea (including a plan request) keeps its result in the mounted card and leaves the next greeting candidate list.
Successful home opens determine the held suggestion, with responses from before the action ignored for that purpose.

**Calendar answers.** In a range, the sentence leads with the first row the card draws and names its day before its time, using today or
tomorrow when applicable. The time is included only when the row starts on the day it is drawn on. A single day still leads with a timed row.
The sentence stays under 160 characters. Asks about tonight keep the model's text and the card. A title search in `get_calendar_events`
normalizes both strings to NFC and ignores case. ASCII words match whole words, non-ASCII words match substrings, and a title search
with no letters or digits matches as a plain substring.

**Activity routing.** The place lookup guard looks for a named kind of place, including food words before “place” or “places”.
Open activity asks, including “can do”, “something”, “anything” and “adventure”, can use `fun`.
Mentioning a library, museum, park, playground or cinema by itself leaves the activity route available.

## Contracts for piece 4

**Where.** The proof lives in `chauffeur/tools/argyle_character/` and the app never loads it. On go, the chosen look moves to
`chauffeur/static/argyle_character.js`. On no-go the folder is removed and an artist spec is written instead.

**One module per direction**, an ES module on the vendored three.js r187, no other library, no image or model files:
`export function build(THREE, { dark }) -> { root, setDark(bool), pose(name, t, level), update(dt), dispose() }`.
- `root` is a `THREE.Group`: feet or lowest point at y = 0, about 1 unit tall, facing +Z, everything the character needs except the camera and renderer.
- `pose` is a pure function of its arguments: the same name, time and level give the same picture. Names: `idle`, `listening`,
  `thinking`, `speaking`, `done`, `couldnt`, `asking`. `level` is the reply loudness, 0 to 1, and opens the mouth.
  The app sets `idle`, `listening`, `thinking` and `speaking` today, so those four keep their exact names.
- Transparent canvas: it must sit on the app's light and dark pages with no box, plate or halo edge.

**Budgets**, read from `renderer.info` and the GL program list with one character on screen: 6 draws, 15k triangles, 2 programs,
4 texture units, no extra render pass (so no `transmission`), no more than 250 KB of extra download, one frame under 4 ms on this PC.

**Order.** Task 13 gives three directions as stills in the idle pose. The owner picks one. Task 14 gives that one all seven poses and
the clip. The owner says go or no-go. Nothing in the app changes before go.

**Owner's choice, 2026-12-27: Drop only for now.** Mochi and Lantern stay as stills and get no further work.

**Drop's interface for task 14** adds to the module contract above:
- `build(THREE, { dark, look, mesh })`. `mesh` is the baked geometry, fetched by the caller. `look` is
  `{ tint, milk, finish, iris, eyeShape, tip }`, every key optional, with today's Drop as the default. `setLook(look)` changes it live.
  `tint`, `milk` and `iris` are colours and `finish` is 0 (clear) to 1 (milky): all uniforms, so no recompile. `tip` is its own mesh part, so a hat can replace it.
- `anchors`: `{ hat, glasses, scarf }`, `Object3D`s that follow the body through every pose.
- `setState(name)` eases from the current pose to the next in about 250 ms inside `update(dt)`. `setLevel(0..1)` drives the mouth.
  `pose(name, t, level)` stays pure, for stills and tests.
- `warm(renderer, camera) -> Promise` compiles without blocking the page (`compileAsync`).

**Startup budget on this PC:** no main-thread block over 50 ms for geometry, baked file at most 150 KB, first shader compile under 500 ms and off the main path.

### Drop on Argyle home (task 15, owner's go 2026-12-27)

**The seam is today's call:** `ArgyleOrb.setState(el, state, level)`, with the same callers. `state` may now also be `done`, `couldnt` or `asking`;
the glass orb draws those as `idle`, as it already does for unknown names. `ArgyleOrb.getState(el).state` returns the name that was set.
The three home orbs (`.ah-orb-hero`, `.ah-orb-compact`, `.ah-orb-listening`) show the character. The wall panel keeps the glass orb: its orb shows
listening and thinking, and the shared-screen look belongs to piece 5. The tab bar orb and the grid tile show a still of the character.

**Files.** `static/argyle_character.js` (module: Drop only, no mesher), `static/argyle_character.mesh.bin`, `static/argyle_character_home.js` (classic script: loading,
canvas, loop, fallback) and stills. The home script gets its versioned addresses from the template and imports three.js itself, at the earliest one idle moment after the
first greeting is on screen. Page JS uses relative addresses only.

**One picture at a time.** One renderer and one canvas, moved to the home orb that is visible. The canvas is larger than the button and never takes a tap.
The still is there from the first paint, and the live character fades in over it in the same pose. No layout moves.

**Falling back.** No WebGL 2, or a real compile or build failure while the page is visible and the context is alive: the glass orb takes over,
and that phone starts with the orb next time until the app's version changes. A failed download, or any failure while hidden or offline,
disposes the character and shows the still; the next visible open or return to the app tries again. Three failed downloads in one page session
give the glass orb for that session only. A second context loss also gives the orb for that session only; five minutes of drawing forgets a loss.
One loss during warm-up counts once: dispose and load once more. While a context is lost, the still follows the state. If it is still lost at the
next visible open or return, dispose and load again, with only one live context. Reduced motion: a still per state, no WebGL and no three.js download.

**Cost.** Module and mesh at most 250 KB beyond three.js (427 KB gzipped, cached after the first open). 30 frames a second at rest, 60 while something happens, none when hidden,
covered or off screen. If frames run slow the pixel ratio steps down (3, 2, 1.5).

**Mouth.** The reply's loudness is measured from a decoded copy of the audio, read at the player's current time. The playing path itself is not touched:
phone speech was proven on a device and must stay as it is. If the copy cannot be decoded, a gentle invented rhythm moves the mouth.

**When.** `asking`: a yes or no from the person is on screen. `done`: something the person asked for was carried out, once, then `idle`.
`couldnt`: the ask failed or Argyle could not do it, once, then `idle`. Reading out an answer is `speaking`. A newer state always wins.

**Where the reaction comes from (task 15b).** The server decides, never the words of the reply. Argyle's reply message carries `argyle_outcome`: `done` when a tool that changes something
succeeded in this turn, `couldnt` when the turn failed or gave up, otherwise the field is absent. A read, a card on screen or a proposal waiting for approval is not `done`.
`asking` is a card on screen still waiting for a yes or no (a proposal or an ask), or a reply with `argyle_pending_question`. An offer button under a card is not `asking`.
A tap that approves or answers yes gives `done` or, if it failed, `couldnt`; dismissing gives neither. Each reaction plays once per message. One that arrives during speech waits for
the end of the speech and is dropped if a new turn or listening starts first.

## Contracts for piece 5

**Order.** Task 18 first (the parts, as art, seen by the owner), then 17 (server and Argyle tool), then 20 (editor, own look on home, household look on the wall), then 19.

**The look.** `{ tint, iris, finish, eyes, hat, glasses, scarf }`. `tint` and `iris` are `#rrggbb`, any colour. `finish` is `clear`, `milky` or `pearl`. `eyes` is `round` or `almond`.
`hat`, `glasses` and `scarf` are `null` or `{ id, color }`. The choices, labels, default colours and swatches live only in `static/argyle_parts.json`, read by the server and the phone.
A swatch is a shortcut, never a limit. An unknown id, or a bad colour in a saved record, falls back to the default for that key and never breaks a page.

**Parts module** `static/argyle_parts.js`, loaded only when something is worn or the editor is open, so a bare Drop costs nothing more than today:
`export async function loadParts(THREE, { hat, glasses, scarf }, meta, { url }) -> { mesh, setDark(bool), triangles, dispose() }`, with each part sculpted offline like the body and kept in `static/argyle_parts/<kind>_<id>.bin`.
One mesh for everything worn, one draw, colours per vertex; only the worn files are fetched. `argyle_character.js` gains `setParts(parts | null)`, which hangs the mesh on the
body so it follows every pose, hides the tip under a hat that covers it and keeps the default look unchanged to the pixel. `setLook` also takes the catalogue names for `finish` and `eyes`.
`milk` is worked out from `tint` unless it is given. The ground shadow takes the tint. The body keeps the picked hue; its outer edge is at least 3:1 against the light and dark page.

**Budget with the most worn:** 6 draws, 35k triangles (raised from 15k on 2026-12-27: the first pass was too coarse), 4 texture units, 24 KB for the loader, 120 KB per part. Aim for the present 2 programs by sharing the character's; a third is allowed only
while something is worn, compiled off the main path in under 500 ms cold, and reported.

**Saving.** `services/argyle_look.py`, modelled on `services/argyle_style.py`: `member.argyle_look` (absent means the household's) and the household setting `argyle_look` (absent means the default).
Each person sets their own, a parent sets the household's. Family avatars are not touched. Argyle can change it when asked, for the asker, or for the household when a parent asks.

**Pictures of a look.** The still at first paint, the tab bar, the grid tile and reduced motion must show the person's own Argyle, never a flash of the default. The phone draws the same set as
`static/argyle_stills/` (7 states and `small`, light and dark) from the live character after a look changes, and sends it with the look's key. The server decodes, checks size and shape, re-encodes to
WebP and serves it by key. When a look has no pictures yet (Argyle changed it), the next phone that shows it draws them; until then the default pictures stand in only where no live character can run.

**Wall panel and shared screens** show the household's Argyle live, the same character as on the phone (owner, 2026-12-27: "No avatar on a panel?"). It replaces the glass orb there, the default
Drop included, so no household choice is needed first. It draws only while it is on screen, at most 30 frames a second at rest, and stops while the house twin is on screen, the screen is asleep or the page is hidden;
the still picture for the state stands in then, and wherever WebGL fails. No second live context is kept beside the twin's. The cost on the Pi is unmeasured until the owner reads it on the panel.

## Tests for piece 1

New: `test_argyle_agree_contract.py`. Neighbours: `test_day_range.py`, `test_attached_card.py`,
`test_app_cards.py`, `test_chores.py`, `test_pwa_cards_mount.py`, `test_pwa_week_card.py`,
`test_pwa_household_cards.py`, `test_argyle_live.py`, `test_argyle_check.py`.
