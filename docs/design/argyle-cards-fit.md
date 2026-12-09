# Argyle's cards fit the answer

Build fbc08c, 2026-12-08. Bug fix on Argyle home (docs/design/argyle-home.md, argyle-home-focus.md).

## What is wrong

Owner reports on v2.499.1073, read against the code:

| Ask | What showed | Cause |
|---|---|---|
| "Schedule for Thursday" | Text wall | `day` takes only today, tomorrow or YYYY-MM-DD; the model did not convert, gave up on the card and wrote text. The instant matcher (`pwaCardMatch`) knows only today/tomorrow. |
| Greeting "Your day" at 8:23 PM | Two Past items first | The compact view is the whole My Day node clipped from the top. |
| "Chores" | Tabs and one faded row | Same clip (`.ah-summary-host` max-height 244 px, 168 px with the keyboard): tab chrome eats the space; Verify is below the fold. |
| "Who's driving" | Empty 8 AM grid | `plan_day` mounts the hourly timeline; the drives sit at 5-9 PM, out of the clipped window. |
| "What's for dinner" | Text | There is no meal card. Dishes have `image_url`, hands-on time and sides. |
| Restaurants | Promised a board, showed another project's board, then the plan approval lived only in chat | (1) No rule against claiming work before the tool call succeeds. (2) `projects` takes no params, so it showed the latest project (a child's concert outfit board). (3) `planned._ask` posts a DM and a mission step; Needs you and the greeting never read mission asks. |

Two root causes: cards in Argyle home are full app surfaces clipped to a fixed height, not views designed to answer; and the model has too few card parameters, so it falls back to text.

## Rules

1. **Every card has a compact view that leads with the answer.** Start at now (today) or at the asked day; next or most urgent first; no tabs or filters; actions visible. A card with no compact view shows at its natural height, scrolling inside the space above the ask field, never clipped to 244 px. **Show all** opens the full surface in the sheet, as today. Nothing is removed from the full surfaces.
2. **Known subjects answer with a card.** Schedule (any day), drives, chores, dinner, lists, tasks, projects and boards. Text only when no card fits.
3. **Never claim work that has not started.** Say "on the board" only after the call that makes it succeeded; otherwise ask the one question needed or start it.
4. **What waits on you is a card, and it is there when you come back.** Plan approvals, mission questions and picks on a board are Needs you items with the action on the card. Argyle home opens on the first one. A board that finished in the background leads the next greeting once.

## Card by card

- **Day** (`day`). `date` takes today, tomorrow, a weekday name (the next one, today counting as today) or YYYY-MM-DD; resolved on the server against the household clock and stored as a date. Compact: for today, rows from now on (a "2 earlier" line folds the past); for another day, that day's rows from the top. Same row builder as My Day, so it looks like the greeting card the owner liked. Instant phrases gain weekday names ("thursday", "schedule thursday", "what's on friday").
- **Drives** (`plan_day`, same id, "Who's driving"). Compact: a list of the day's next drives (time, who drives, who rides, where, leave by), from now on for today. Opened: the full Plan timeline as today.
- **Chores** (`chores`). Compact: rows waiting on your OK first with **Verify** on the row, then yours, then open ones; no tabs; at most 5 rows plus "3 more". `segment` stays for the full view.
- **Dinner** (`meal`, new). `date` like `day`. Compact: the planned dish's photo, name, hands-on time, sides and a recipe link; nothing planned says so and offers Plan dinner (opens the existing meal flow). Instant phrases: "dinner", "what's for dinner", "dinner tomorrow".
- **Projects** (`projects`). New optional `project_id` and `board_id`. With an id: that project or board. Without: the project list, never one project's board. A `board_id` from a project that does not match the conversation's subject is refused with a sentence the model can read.
- **Needs you** (`needs_you`). Gains mission asks and plan approvals (`kind: mission_ask`) with Approve / Change on the row, calling the existing mission routes.

- **Go there** (`open_on_phone` route, today a black bubble with the address). Becomes a place card: event name and time, place name and address, a static route map from home (Mapbox Static Images, the provider `services/maps.py` already uses, with its monthly cap), drive time and leave by, and the **Directions** button in the person's nav app. No Mapbox key, or over the cap: the same card with a drawn pin-and-line placeholder, never a broken image.

## Design is owned by parts, not by the model (no whack-a-mole)

The model is good at choosing what matters and bad at layout; asking it to design each card gives a different, mostly plain result every time. So the split is:

1. **Rich parts that point at real records.** `compose_card` gains parts that take an id, and the server fills the look from the record: `event` (title, time, place, who), `place` (name, address, route map, leave by), `dish` (photo, hands-on time, sides), `person` (avatar, status), `board` (cover image, top picks). The model writes `{type: 'event', id: 'ev1'}`, never pixels or prose for these. Catalog cards and phone actions draw from the same parts, so one fix improves every card that uses the part.
2. **Layout rules in the renderer, not the prompt.** One design system (docs/ui_design_guide.md): an image or map leads when the record has one; one headline and one line; at most one primary action; long lists fold to the first few plus "N more". A card made only of text when a part with an image fits is upgraded by the server, not left to the model.
3. **The server attaches the card when the model forgets.** A reply about a known record (it called a tool that returned an event, dish, place or board) with no card gets the matching part card attached. Text-only replies stay only where nothing fits.
4. **A look critic in the loop.** The eval renders every answer's compact card at 390x844, screenshots it, and a vision model scores it against a short rubric (leads with the answer, uses the image or map that exists, no wall of text, action visible, nothing clipped). Scores are reported with the eval; the nightly baseline runs it. Low scores point at the part or rule to fix, so taste is measured, not argued card by card. Never at answer time: it costs a vision call and seconds per reply.

## Model side

- `show_card` description gains a subject-to-card map and the new params; `app_cards.validate` resolves weekday names.
- Rule 3 goes in the chat prompt beside SOLVE IT, plus a server check: a reply saying a board or options are "ready", "on the board" or "coming" with no successful project or board call in the turn is retried once with that note (same retry path as the give-up retry).
- Eval: extend `tools/argyle_eval.py` with the fixed asks below, scored card-or-text and right card/params.

## Return to the app

- Argyle home's greeting candidates put Needs you first when it holds a `mission_ask` (ahead of a drive underway only when the drive is not live).
- A board that finished in the background since the person last opened Argyle home leads the next greeting once ("Your restaurant options are ready"), opening that board.

## Check

Fixed asks on demo data at 390x844 and 360x780, light and dark, judged by screenshots of the compact card, not the opened one: today (morning and 8 PM), Thursday, who's driving, chores (with one to verify), dinner (with and without a photo), projects, a board. Plus the restaurant flow end to end: ask, board started, leave Argyle home, return: the approval card is the greeting and Approve works on it. Eval: card-or-text on the fixed asks, real model.

Look critic: every fixed ask's compact card scores at least 4 of 5 on the rubric, and the Go there card is checked with and without a map key.

Cost: no new requests on open; compact views read data already loaded for My Day and Chores. Dinner reads the week's dinners once per open. A route map is one Mapbox static request per event per day, cached on the server and counted against the existing Mapbox cap.

## Pieces

1. **Cards that answer.** Rules 1-2 and the rich parts: event, place (route map), dish, person, board parts; compact Day (any date, from now), Drives list, Chores (Verify first), the new Dinner card, the Go there card, weekday dates, instant phrases, server-attached cards, card-first prompt, eval with the look critic. *Once landed:* asking for Thursday, drives, chores, dinner or directions gives a good-looking card that answers on the phone without tapping.
2. **Waiting when you come back.** Rules 3-4: no promised work, projects/board ids, mission asks and plan approvals as Needs you cards with Approve, the greeting opens on them, finished boards lead the greeting. *Once landed:* the restaurant flow works end to end, and leaving and coming back shows what is waiting.

## Split

Codex: server and model side (app_cards params and weekday dates, meal data route if needed, prompt rules, the claim check, mission asks in Needs you, eval). Gemini: the compact views and their screenshots. Claude: contract, reviews, look checks.
