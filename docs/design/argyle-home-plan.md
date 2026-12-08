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

## Piece 2 — cards Argyle builds (outline)
- Task 6 (Claude): `services/built_cards.py` parts schema + validator + tests.
- Task 7 (Codex): `compose_card` tool, Keep/remove routes, kept cards' read-only
  sources rerun on the server with no model, Mind attaches built cards.
- Task 8 (Gemini): the built-card builder in the phone look, Keep, long-press
  remove, kept cards in chips and recent.
- Task 9 (Claude): review, land the piece.

## Piece 3 — talking to the card (outline)
- Task 10 (Codex): the card on screen rides the ask as context; beat offers
  become proposals; notifications deep-link into Argyle home with their card.
- Task 11 (Gemini): offer buttons and the notification landing.
- Task 12 (Claude): final review, land.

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
