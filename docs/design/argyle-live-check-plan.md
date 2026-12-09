# Argyle live check: plan

Design: `docs/design/argyle-live-check.md` (approved 2026-12-09).

## Split

- Codex: Task 1 (server check endpoint and check mode), Task 3 (navigate fix, server and phone JS).
- Gemini: Task 2 (live runner, Playwright capture, compare sheet). It can drive Chromium.
- Claude (manager): plan, reviews of each other maker's work, live runs, before/after pictures.

Jobs run one at a time, so Task 2 builds against Task 1's committed endpoint.

## Contract: `POST /api/argyle/check`

Tier PARENTS (rule in `services/auth.py`). Request `{"ask": "<text up to 2000 chars>"}`. The actor is the member the token names.

Response 200:
```json
{"reply": {"body": "...", "card": {...} | null, "device_action": {...} | null,
           "sender_member_id": "argyle", "id": "check-<uuid>"},
 "tools": [{"name": "open_on_phone", "args": {...}, "ran": true, "status": "success"}],
 "skipped": [{"name": "add_to_board", "args": {...}}],
 "elapsed_ms": 1234,
 "error": "<short reason, only when the agent failed>"}
```
Notes for the runner: `skipped` can repeat a tool the model called twice (count distinct). `ran` is true only when a handler actually ran. With no Argyle DM yet, `focus_key` is `None` (not parity; the runner flags it). Map caches (geocode, travel time, traffic, route geometry) are written as in the DM: they hold public map data, not household state.

`reply` is exactly the message `_run_argyle_mention` would have posted for a personal Argyle DM with no prior history (same `process_agent_request` arguments: `source="family"`, `style_member=actor`, `focus_key="channel:<actor's Argyle DM id>"`, card offer kept). Nothing is posted, no history is written, no background refresh fires.

## Task 1 (Codex): check endpoint and check mode

Files: `services/agent_tools_v2.py` (`execute_tool`), new `services/argyle_check.py`, `main.py`, `services/auth.py`, `tests/test_argyle_check.py`.

- `argyle_check.CHECK_TOOLS = missions.READ_TOOLS | {open_on_phone, show_card, compose_card, get_weather, get_drive_digest, get_eating_plan, get_week_dinners, get_household_status, get_tonights_plate}` (only those that exist in `TOOL_HANDLERS`).
- A ContextVar `argyle_check.active` holds a recorder. `execute_tool`: when active and the name is not in `CHECK_TOOLS`, record `{name, args}` in `skipped` and return `{"status": "error", "message": "Not run in check mode: <name> would change the house."}` without calling the handler. Every call, ran or skipped, goes to `tools`.
- Audit `process_agent_request` and what it calls for writes outside `execute_tool` (memory, style learning, gaps, usage, conversation logs, mission launches, proposals). In check mode each is skipped or, where it is only a usage/cost log, allowed. List every one in the report.
- `run_check(ask, actor) -> dict` returns the contract. The DM argument building is shared with `_run_argyle_mention` through a small helper, not copied.
- Tests first (plain script, TestClient, the model stubbed): parent gets the contract shape; child and device tokens get 403; a write tool the stub model calls is skipped and its handler is never called; a read tool runs; no chat message, proposal or memory row is written; `open_on_phone` route ask returns `device_action`; `tests/test_auth.py` stays green.
- Out of scope: the runner, the navigate fix, any UI.

## Task 2 (Gemini): live runner

Files: new `tools/argyle_live.py`, new `tools/argyle_live_asks.json`, `tests/test_argyle_live.py`.

- `--base http://192.168.68.121:8000/` (default), `--token-file <path outside repo>` (required), `--sign-in` (prompts email and password with getpass, signs in through the app's login API, writes only the member token to the token file), `--out <folder>` (default `E:/repositories/Chauffeur-live-checks/<YYYYmmdd-HHMM>/`, refuse a folder inside the repo), `--only id,id`, `--compare <earlier run folder>`.
- Ask file: about 20 rows `{"id", "ask", "expect": {"kind": "app_card"|"built_card"|"device_action", "card": "...", "parts": [...], "device_action": "route"}}`. Ask 1 is `navigate-afterschool`: "Navigate to afterschool academy", expect built_card with a place part and a route action. Others: navigate to the next event by title, navigate to a plain address, today, Thursday, drives Friday, who's driving today, chores left, dinner tonight, this week's dinners, weather, my week, shopping list, my projects, find a pizza place nearby, put a restaurant on a board (expect skipped `add_*` tool, not a card), call a parent, text a parent, household status.
- For each ask: POST the check endpoint, store the JSON in `<out>/<id>.json`, score structure against `expect` (pass / fail with a one-line reason), then render: open the live Argyle home at 390x844, device scale 2, signed in with the token, and inject the check reply with the same route interception `tools/demo_capture.argyle_reply` uses (DM id, messages GET returns `[user, reply]`, POST fulfilled locally, so nothing reaches the real DM), wait the way `tools/argyle_look._capture_look_pages` waits, screenshot `<out>/<id>.png`. Use installed Chrome (channel `chrome`).
- `<out>/index.md` and `<out>/index.html`: table of ask, expected, got, pass/fail, picture. `--compare` adds a before column and writes `<out>/compare-<id>.png` side-by-side images (Pillow if present in the venv, else an HTML page only; report which).
- The token never goes to stdout, the results, or any URL query string (use the header).
- Tests first, offline: ask file schema, scoring for each expect kind, refuses an `--out` inside the repo, token not in written files, compare pairing. A fake local server for the POST; Playwright capture is checked by one run against a local demo app (`tools/demo_capture.py` isolation) if feasible, else say so.
- Out of scope: nightly scheduling, vision scoring.

## Piece 1 landing

Bump, capabilities entry, land with `--piece "Argyle live check"`. Owner updates the add-on; manager signs the runner in and takes the **before** run.

## Task 3 (Codex): navigate to any destination

Files: `services/phone_actions.py`, `services/agent_tools_v2.py` (`handle_open_on_phone`), `services/rich_parts.py`, `services/built_cards.py`, `main.py` (`/api/argyle/route_map`), `static/pwa_built_card.js` and/or `static/pwa_home.js`, tests. Brief written after piece 1 lands, from the before run.

## Piece 2 landing

Bump, capabilities entry, final `land`. Owner updates; **after** run; before/after posted.
