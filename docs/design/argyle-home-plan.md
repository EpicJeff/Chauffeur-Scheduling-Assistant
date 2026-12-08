# Argyle home — plan

Design: docs/design/argyle-home.md (approved 2026-12-07). Build 237c87.
Pieces 2 and 3 get their detailed tasks when piece 1 lands; their outlines are
here so the task list is whole.

## Contract (Task 1, Claude, committed first)

- `chauffeur/services/app_cards.py`: `CATALOG`, `CARD_IDS`, `validate(card,
  params) -> (card, clean)` (ValueError with a plain sentence),
  `message_card(card, params) -> {'kind':'app_card','card','params','title'}`,
  `tool_description()`.
- `chauffeur/static/pwa_cards.js`: `PWA_CARD_IDS` (pinned equal to the
  server's), `pwaCardMatch(text) -> {card, params} | null` (instant questions),
  `pwaGreetingCandidates({needs, rows}, now) -> [{card, params, why}]`,
  `pwaRecentPush(list, entry, max)`, `pwaCardKey`; page registry
  `PwaCards.register(id, {mount(el, params) -> restore | null})`,
  `PwaCards.mount(id, el, params)`, `PwaCards.has(id)`.
- Tests: `tests/test_app_cards.py`, `tests/test_pwa_cards.py`.

Greeting order (design, plus one refinement): a drive already underway; anything
waiting on you (request, review, proposal, needs a driver, status day); a drive
within three hours; the next timed thing today (skipped when a drive card above
already shows it); the day. The "drive underway" rule comes first because a
person on the road needs the drive card above everything else.

## Piece 1 — Argyle home on the phone

### Task 2 (Codex): server
- `show_card` tool in `services/agent_tools_v2.py`: schema `{card: enum
  CARD_IDS, params: object, line: string (required, one or two plain
  sentences)}`; handler validates through `app_cards.message_card` and returns
  `{'status':'success','message': line,'card': <card>}`, or
  `{'status':'error','message': <the ValueError sentence>}`. Exposed wherever
  `get_weather` is exposed to family/DM turns; listed in `REGISTRY_EXCEPTIONS`
  (chat-only). Description = "Show one of the phone app's cards…" +
  `app_cards.tool_description()` + "Use a card whenever one fits; otherwise
  answer in words."
- `services/agent_router.py`: an explicit `show_card` branch like
  `propose_family_action`: `card = res['card']` on success for every source
  (not only voice); `show_card` is a terminal success when it has a line, so a
  plain "show my day" costs one model call.
- Per-person switch: member field `argyle_home` (bool, default false). Route
  `POST /api/me/argyle_home {on: bool}` for the acting member only, with its
  rule in `services/auth.py`; the field is present in whatever member payload
  the phone already loads for the signed-in member.
- Usage: `app_tab` accepts the category `argyle_home`.
- Tests first: `tests/test_show_card_tool.py` (handler accept/refuse; router
  branch sets `card` for a family DM turn with a stubbed model; terminal);
  `tests/test_argyle_home_route.py` (TestClient: on/off for self, another
  member refused, unauthenticated refused, field round-trips, route classified).

### Task 3 (Gemini): the Argyle home screen
- `static/pwa_home.js` (`window.PwaHome`) + styles in `static/pwa_shell.css`,
  mounted from `templates/app.html` for adults when the member's
  `argyle_home` is on.
- Layout (phone look tokens, sky wash): the orb (existing `ArgyleOrb`, larger,
  centred, states listening/thinking/speaking), the beat (label, one or two
  lines, optional offer button, card host), suggestion chips (My day, Who's
  driving, Chores, Lists, Needs you), the recent-cards strip, the always-there
  text field (tap orb = type, hold = talk, as `pwaArgyleBindOrb`).
- No tab bar while Argyle home shows. A floating "full app" button and a swipe
  up open the full app (today's shell, `setView` as now); the full app's top
  level Back returns to Argyle home. More gains "Argyle home" (switches it on
  and opens it); Profile gains the switch.
- Asking: `pwaCardMatch` first (instant card + the My Day sentence builder's
  words where it applies, no network beyond existing reads); otherwise post to
  the Argyle DM exactly as `PwaArgyle.send` does and draw the reply from the
  message (`body` -> bubble/beat lines, `card` -> card host). Typed asks stay
  silent; held asks speak (existing `ChauffeurPhoneVoice` host).
- Greeting: on open, `pwaGreetingCandidates(pwaNeedsYouInputs-derived needs,
  rows)`; card + "why" line; horizontal swipe shows the runner-up.
- Cards mount via `PwaCards.mount`; a card with no registry entry yet or a null
  mount shows its title with "Open in the app".
- Offline / Argyle unreachable: plain bubble ("I can't reach Argyle right now.
  The chips still work."), chips and instant cards keep working.
- `app_tab` usage `argyle_home` on open.
- Tests first: `tests/test_pwa_home.py` (jsdom: builds once, no tab bar,
  chips route through pwaCardMatch, unmatched text posts to the DM, recent strip
  order, full-app button and Back, offline bubble);
  `tests/test_pwa_argyle_home_live.py` (Playwright, demo data: switch on in
  Profile, greeting card visible, "my day" instant card, full app and back,
  contrast via `tests/pwa_vocab_checks.py`); demo shot `argyle_home` in
  `tools/demo_capture.py` with `tools/demo_seed.py` data.

### Task 4 (Codex): cards on the phone
- One `PwaCards.register` per catalog id, each ADOPTING the builder's own node
  (the PwaNav rule: move in, return on restore, never clone, no duplicate ids):
  next_thing (the hero), needs_you (the pile), day (brief day section for the
  date), plan_day (Plan timeline for the date), drive (`#action-sheet-content`
  for the event's leg), chores (`#chores-content` with the segment), lists
  (`#house-lists`, scrolled to list_id), tasks, projects (`#projects-container`),
  rewards.
- Chat cards: `renderCard` kinds shown in Argyle home in the phone look (the
  old dark chat classes replaced by phone tokens there; Messages unchanged
  unless it already uses the phone look).
- `renderCard` gains `app_card`: in Messages, a compact card with the title and
  "Show" (opens Argyle home with that card when it is on, else the matching
  full-app screen).
- Tests first: `tests/test_pwa_cards_mount.py` (jsdom: every id registered;
  mount moves and restore returns the node; restore idempotent; a missing drive
  returns null); live coverage added to `test_pwa_argyle_home_live.py`.

### Task 5 (Claude): piece 1 land
Browser look (default, each card, dark and light, 360/390), open-to-greeting
time vs My Day, review by a different maker, capabilities entry, version bump,
`em.py land --piece "Argyle home on the phone"`.

## Piece 2 — cards Argyle builds

### Task 6 (Claude): contract, committed first
- `chauffeur/services/built_cards.py`: `validate(card, member_ids=None, now=None)
  -> clean card` (`kind` 'built_card', `header`, `parts`, `buttons`, `sources`,
  server `as_of`; ValueError with a plain sentence), `message_card`,
  `keepable(card)`, `resolve(card, results, now=None)` (pure refresh from one
  tool result per source), `tool_description()`, `SOURCE_TOOLS` (read-only
  tools a kept card may rerun), `SCREENS`, part and button kinds. The module
  docstring is the shape reference.
- `tests/test_built_cards.py`.

### Task 7 (Codex): server
- `compose_card` tool beside `show_card` in `services/agent_tools_v2.py`:
  schema `{card: object, line: string required}`; handler validates through
  `built_cards.message_card(card, member_ids=<active family ids>)` and returns
  `{'status':'success','message': line,'card': <card>}` or the error sentence.
  Exposed, gated and voice-guarded exactly like `show_card` (adults only, not
  voice, not missions; `REGISTRY_EXCEPTIONS`); terminal like `show_card`. Its
  description says to use `show_card` whenever a catalog card fits.
- Kept cards: SQLite table `kept_cards` (id, member_id, card json, created_at,
  last_opened_at, open_count), at most 12 per member. Routes for the acting
  member only, rules in `services/auth.py`: `GET /api/me/kept_cards`;
  `POST /api/me/kept_cards {card}` (revalidates, refuses a card that is not
  `keepable`); `DELETE /api/me/kept_cards/<id>`; `POST
  /api/me/kept_cards/<id>/refresh` (reruns each source through
  `TOOL_HANDLERS` as the acting member, `built_cards.resolve`, bumps
  open_count; no model call; a failing source reads as `{}`, never a 500).
- `POST /api/me/card_proposal {action_type, summary, payload}`: adults only;
  checks the shape as a built-card propose button and creates the proposal
  through `chat_actions.create_action_proposal` as the acting member; returns
  its card.
- Mind: an insight from `deep_think` may carry `card` (a built card, validated
  with the family's ids; an invalid one is dropped and logged, the insight
  kept). Stored on the insight and exposed wherever the phone reads insights.
  No new model calls.
- Carry from piece 1: drive params gain optional `leg_id` (`app_cards`
  CATALOG + tests; `pwa_card_mounts.js` driveRow prefers it; the Show from a
  drive sheet passes its leg).
- Tests first: `tests/test_compose_card_tool.py`, `tests/test_kept_cards_routes.py`,
  `tests/test_mind_built_card.py`; `test_app_cards.py`, `test_pwa_cards_mount.py`
  extended for leg_id.

### Task 8 (Gemini): the built card on the phone
- `static/pwa_built_card.js`: `pwaBuiltCardEl(card, opts)` draws every part in
  the phone look with textContent only (never innerHTML from card text), "as
  of 4:12", person colours and avatars from the family the phone has, a tick
  only on items with a ref (through the existing chore/task/list tick paths).
  Buttons: open_card mounts the catalog card, open_screen opens the full app
  there, reply sends as a chip does, propose posts `/api/me/card_proposal` and
  shows the returned proposal card.
- Argyle home: a reply carrying a `built_card` draws it in the card host;
  Keep (only when keepable) posts it; kept cards show in the chips row and
  recent strip, open through refresh, and long-press removes (with the phone's
  own confirm sheet, no browser dialogs). Messages: `renderCard` `built_card`
  as a compact title + Show, like `app_card`. Greeting: an insight carrying a
  card is offered as a runner-up (never first).
- Tests first: `tests/test_pwa_built_card.py` (jsdom: every part, markup in
  text stays text, buttons dispatch, Keep shown only when keepable, long-press
  remove); live coverage in `test_pwa_argyle_home_live.py`; demo shot
  `argyle_home_built`.

### Task 9 (Claude): piece 2 land
Look check (default, built card, kept chip, dark/light, 360/390), review by a
different maker, capabilities entry, version bump, `em.py land --piece "Cards
Argyle builds"`.

## Piece 3 — talking to the card

### Contract (Claude, committed first)
- `chauffeur/services/card_talk.py`: `deep_link(card, params, path)`,
  `screen_context(raw, member_ids) -> {'kind':'card',card,params,title} |
  {'kind':'built_card',title,lines} | None`, `context_prompt(ctx)`,
  `validate_offer(raw)`; outcome statuses `done|pending|error`. The module
  docstring is the shape reference.
- `static/pwa_cards.js`: `PWA_CARD_PARAMS` (pinned to the catalog's
  parameter names), `pwaCardFromQuery(search) -> {card, params} | null`.
- Tests: `tests/test_card_talk.py`, `tests/test_pwa_cards.py` extended.

### Task 10 (Codex): server
- Screen context: `POST /api/channels/{id}/messages` keeps the `drive`
  context as today; any other context goes through
  `card_talk.screen_context(req.context, member_ids=<active family ids>)` and
  is stored only on a message in the sender's personal Argyle DM.
  `_run_argyle_mention` reads the stored context of `message_id` and passes it
  to `process_agent_request(..., screen_context=ctx)` (new keyword, default
  None), which appends `card_talk.context_prompt(ctx)` to the system prompt.
  No other caller changes.
- Offers: `show_card` and `compose_card` schemas gain optional `offer`
  (object: label, action_type, summary, payload). The handler checks it with
  `card_talk.validate_offer` (an invalid offer refuses the call with its
  sentence) and sets `card['offer']`; the offer is dropped for a member who is
  not `_is_admin_member`. Descriptions: "offer is the one action you suggest,
  as a yes/no question; the person's tap is the yes and does it."
- `POST /api/me/card_offer {message_id}`: acting member a parent or adult
  (`_built_card_actor`); the message must be from Argyle, in the actor's
  personal Argyle DM, with `card.offer`. If `offer.outcome` exists, return
  it (idempotent). Else, under a per-message lock:
  `chat_actions.create_action_proposal(..., created_by_member_id=actor)`,
  bind the proposal to the channel, `act_on_proposal(id, 'approve', actor)`,
  record `offer.outcome = {status: done|error, message, proposal_id}` with
  `storage.update_chat_message_card`, fire the message-changed stream event
  Messages already listens to. Returns `{outcome, card}`.
- Notifications open the card (`card_talk.deep_link` on the existing path,
  which stays): parent pushes in `_notify_kids_ride_started` and the
  new-time push -> `drive` (event_id, leg_id); chore pushes ("New chore
  posted" -> available, "Chore ready to verify" -> check, the claimant's ->
  mine); "New proposed events" and the coverage nudge -> `needs_you`;
  "Reward request" -> `rewards`. Kids' pushes unchanged.
- Carry: `_may_show_card` adds `not member.get('system')`; message
  react/edit resolve the viewer through `_acting_id(request, None)`.
- Tests first: `tests/test_card_talk_server.py` (TestClient + stubs: context
  stored for a personal Argyle DM and whitelisted, dropped elsewhere; the
  mention passes `screen_context`; the prompt line reaches the model; offers
  accepted, refused, dropped for non-admins; card_offer runs once, the second
  call returns the same outcome without acting, refused for another member,
  a child, a non-Argyle message, a message with no offer; each listed push
  carries its card link).

### Task 11 (Gemini): the phone
- The ask carries the card: `sendToArgyle` posts `context` from the card on
  screen (`{kind:'card', card, params}` or `{kind:'built_card', card}`), the
  greeting card included. While a card is up, a small "About: <title>" line
  sits above the text field with a clear (×); clearing it or dismissing the
  card sends no context.
- Offers: a reply card with `offer` and no `outcome` shows one offer button
  (its label) under the beat lines; tap posts `/api/me/card_offer` with the
  message id, shows busy, then the outcome message in place of the button.
  A card drawn with an outcome shows the outcome, no button. The compact
  `app_card` / `built_card` in Messages shows the same button and outcome.
- Notification landing: on startup, `pwaCardFromQuery(location.search)`;
  when Argyle home is on for the member, open it with that card up (beat
  label "From a notification", the card joins recent), then remove the
  `card` / `card_*` params with `replaceState`; when it is off, today's
  routing runs unchanged.
- Tests first: `tests/test_pwa_home.py` (context sent and cleared; offer
  button, tap, outcome, outcome on redraw, double tap posts once; linked card
  opens when on and is ignored when off); live steps in
  `test_pwa_argyle_home_live.py`; demo shot `argyle_home_offer`.

### Task 12 (Claude): land
Look check (offer, outcome, "About" line, notification landing; dark/light,
360/390), review by a different maker, capabilities entry, version bump,
final review, plain `em.py land`.

## Piece 4 — Argyle and one thing (design `argyle-home-focus.md`)

### Task 14 (Gemini): mockups — done, shown 2026-12-08
Owner: shortcuts show along the bottom while typing or speaking, reusing
today's chips row and recent/kept tile strip (no new sheet).

### Task 15 (Gemini): the calm screen
Phone only: `static/pwa_home.js`, `static/pwa_shell.css` (Argyle home rules),
Tailwind rebuild if template classes change. No server change.
- Resting screen = orb + line + one thing + ask field + app icon + avatar.
  Hidden by default: date, beat label, why row, dots, carousel peek, "you"
  bubble row, Dismiss pill (kept as a screen-reader-only button), About bar
  (moved into the field), chips, recent/kept strips, the recent view.
- Shortcuts tray: the existing `.ah-chips` row and one tile strip (kept tiles
  first with their star, then the last dismissed card, then recent) along the
  bottom above the dock, shown while the ask field has focus or the mode is
  listening; hidden on blur (after a tap on a chip or tile has landed) and
  when talk ends. Tapping a tile while listening cancels the talk, then opens
  the card. Nothing else changes about chips or tiles.
- About in the field: while a card is up, placeholder "Ask about <title>…"
  and an in-field × that clears the context (today's `ah-about-clear`
  behaviour, same class). Your question stays as faint text above the
  placeholder after sending until you type again.
- Dismiss: swipe down or sideways on the card; next greeting candidate takes
  its place, else orb + line only (no recent view). `PwaHome.dismissCard`
  unchanged as an API.
- Summary cards: the card host shows the card clipped to its head plus about
  three rows with a soft fade (generic, no per-card rewrite); tap on a
  non-interactive part opens the same mounted card in a bottom sheet (×,
  swipe down, Back close it and return the node). Cards shorter than the clip
  show whole and open nothing. Offer button stays outside the clip.
- Suggestion: when the reply carries an offer, the line plus the offer button
  are the one thing; the card becomes the quiet "see <title> ›" link under the
  line that opens the sheet.
- Listening: orb, status, transcript; tray along the bottom; Cancel/Send now
  stay but quiet (text buttons).
- Tests first: update `tests/test_pwa_home.py` and
  `tests/test_pwa_argyle_home_live.py` to the new visibility rules (tray on
  focus/listening only; About via placeholder + ×; dismiss -> next candidate
  or bare; summary clip + sheet open/close returns the node; tile during
  listening cancels talk). Carried nits: `trackMessageOffer` returns early
  when `!offer || offer.outcome || !opts.messageId`; a remote error outcome
  does not refresh today.
- Demo shots: refresh `argyle_home*` shots in `tools/demo_capture.py`.

### Task 16 (Claude): land
Look check 390/360, light/dark, every state incl. tray on focus and while
listening; element count; open-to-greeting no slower than 383 ms median;
Codex review; capabilities entry; version bump; final review; plain
`em.py land`.

## Makers
Codex: server and adoption wiring (Tasks 2, 4, 7, 10). Gemini: the screen and
visual work (Tasks 3, 8, 11). Claude: contracts, reviews, browser checks,
landing (1, 5, 6, 9, 12). Reviews alternate: Codex work reviewed by Gemini and
the reverse.

## Gates
Each task's own tests plus named neighbours, run one file at a time:
`test_pwa_argyle.py`, `test_pwa_argyle_live.py`, `test_pwa_adult_shell_live.py`,
`test_pwa_myday_live.py`, `test_pwa_household_live.py`, `test_pwa_more_live.py`,
`test_argyle_chat.py`. Never `--focus` (it runs the whole set).
