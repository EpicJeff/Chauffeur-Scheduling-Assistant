# Argyle's cards fit the answer: plan

Design: `argyle-cards-fit.md` (approved 2026-12-08). Tests run from `chauffeur/` as plain scripts.

## Piece 1: Cards that answer

### Task 1 (Claude): contract
- `services/app_cards.py`: date params accept weekday names (`monday`..`sunday`, next occurrence, today counts) and resolve them to YYYY-MM-DD on the server; `today`/`tomorrow` stay words. New card `meal` `{date}` (title "Dinner").
- `services/built_cards.py`: rich parts that name a record by id; the server fills `data` (never the model): `event {id, leg_id?}`, `place {event_id, leg_id?}`, `dish {id}`, `person {id}`, `board {id}`. `validate` accepts them; `data` from the model is refused. Resolver hook `RICH_RESOLVERS` (filled in Task 2).
- `static/pwa_cards.js`: `meal` in `PWA_CARD_IDS` / `PWA_CARD_PARAMS`; weekday tails and dinner phrases in `pwaCardMatch`; `pwaCardWeekday(name, now)`; registry entries may carry `summary(el, params) -> restore|null` beside `mount`; `PwaCards.summary(id, el, params)` returns null when the card has none.
- Tests: `test_app_cards.py`, `test_built_cards.py`, `test_pwa_cards.py`.

### Task 2 (Codex): server
- Rich part resolver in `services/built_cards.py` (`resolve_rich(card, viewer)`), viewer-checked like the schedule tools: event (title, start, end, place name, address, who), place (adds `map_url`, drive minutes, leave by from `services/leave_by`), dish (name, `image_url`, hands-on minutes, sides, recipe url), person (name, avatar), board (title, cover, top 3 picks).
- Route map: `GET api/argyle/route_map?event_id=&leg_id=` (auth rule in `services/auth.py`, viewer must see the event) returns a PNG from Mapbox Static Images with the route line from the existing directions call, cached on disk per event, leg and day, counted against the Mapbox cap (`maps.py` usage). No key, over cap or any failure: 204, and the renderer draws the placeholder.
- `open_on_phone` kind `route` for an event returns its `device_action` plus a Go-there built card (header event title and time; parts `place`, buttons none; the device action is the primary button).
- Meal card data: `GET api/argyle/meal?date=` (dish list for the date with the fields above, or `{planned: false}`).
- Server-attached card (`agent_router`): a final reply with no card whose turn called a read tool returning exactly one event, dish or board gets the matching rich-part card. Not for voice or panel.
- `ShowCardTool` description: subject-to-card map (schedule any day -> day; drives -> plan_day; chores; dinner -> meal; shopping -> lists; tasks; projects) and "pass weekday names as given".
- Tests: new `test_rich_parts.py`, `test_route_map.py`; update `test_show_card_tool.py`, `test_auth*` rule check.

### Task 3 (Gemini): compact views
- `static/pwa_card_mounts.js`: `summary` for `day` (today: rows from now, past folded into "N earlier"; other dates: from the top; same row builder as My Day), `plan_day` (the day's drives as a list: time, driver, riders, place, leave by; from now for today), `chores` (waiting on your OK first with Verify on the row, then yours, then open; no tabs; 5 rows plus "N more"), `meal` (photo, name, hands-on time, sides, recipe link; nothing planned: Plan dinner opens the meal flow; full view = all dishes).
- `static/pwa_home.js`: the home host uses `PwaCards.summary` when present; **Show all** mounts the full surface in the sheet and returns to the summary on close. Cards without a summary grow to the space above the ask field and scroll inside; the 244/168 px clip goes.
- Stills (demo data, 390x844 and 360x780, light and dark): today at 9 AM and 8 PM, Thursday, drives, chores with one to verify, dinner with and without a photo.
- Tests: `test_pwa_home.py`, `test_pwa_card_mounts.py` or the existing mounts test, `test_pwa_argyle_home_live.py`.

### Task 4 (Gemini): rich part renderers
- `static/pwa_built_card.js`: event, place (map image leads; placeholder pin-and-line when the map is 204 or fails), dish (photo leads), person, board parts. Layout rules: image or map first, one headline, one line, one primary action, lists fold to 4 plus "N more".
- Go-there card in Argyle home and in Messages: event name and time, place and address, map, drive time and leave by, Directions as the primary button.
- Stills as Task 3, with and without a map.

### Task 5 (Gemini): eval and look critic
- `tools/argyle_eval_cases.json`: the fixed asks (today, Thursday, who's driving, chores, dinner, navigate to an event, projects, a board) scored card-or-text and right card/params.
- `tools/argyle_look.py`: renders each eval answer's compact card in Chromium at 390x844 on demo data, screenshots it, and scores it with a vision model against the rubric in the design (1-5 per item); writes a report beside the eval output.

### Task 6 (Claude): check and land piece 1
Look check, eval and critic numbers, capabilities entry, version bump, final review, `land --piece "Cards that answer"`.

## Piece 2: Waiting when you come back

### Task 7 (Codex): no promised work, right board
- Chat prompt rule beside SOLVE IT; server check: a reply claiming a board or options are ready, on the board or coming, with no successful project or board call this turn, reruns once with that note.
- `projects` card takes `project_id`, `board_id`; no id shows the list; a board from another subject than the conversation's is refused.

### Task 8 (Codex): waiting items
- Mission asks and plan approvals (`planned._ask`, mission ask steps) in the Needs you feed as `mission_ask` with Approve / Change through the existing mission routes.
- Greeting: a `mission_ask` ranks first unless a drive is live. A board finished in the background since the last Argyle home open leads the next greeting once.

### Task 9 (Gemini): Needs you rows and return flow
Mission ask row with Approve on it; return-to-app greeting; live test of the restaurant flow (ask, board started, leave, return, approve). Stills.

### Task 10 (Claude): check and land
Look check, capabilities, bump, final review, plain `land`.
