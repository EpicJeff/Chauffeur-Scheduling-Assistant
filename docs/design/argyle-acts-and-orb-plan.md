# Plan: Argyle solves, no zoom, glass orb

Design: [argyle-acts-and-orb.md](argyle-acts-and-orb.md). Tests run from `chauffeur/` as plain scripts.

## Piece 1: no zoom when typing

**Task 1 (Claude).** `static/pwa_shell.css`: ask field (15px, 14.5px with the
asked line), directory and conversation search fields to 16px; an iOS-only
guard (`@supports (-webkit-touch-callout: none)`) keeps every other text field
at `max(16px, 1em)`. Tests: new `tests/test_pwa_input_zoom.py` (no PWA field
rule under 16px, guard present); `tests/test_pwa_argyle_home_live.py` checks
the ask field's computed size is 16px. Review: Codex. Bump and capabilities
entry, then `land --piece`.

## Piece 2: Argyle solves asks it has no tool for

**Task 2 (Claude). Resourcefulness eval.** `tools/argyle_eval.py` plus
`tools/argyle_eval_cases.json` (~40 asks). Seeds a demo household
(`tools/demo_seed.py` data: members with phones, events with locations,
contacts, chores, meals) into a temp data dir, runs each ask through
`agent_router.process_agent_request` with the real interactive pool, and
scores from the executed tool calls and reply: `solved`, `composed` (card or
phone action), `gave_up` (report_gap cannot or a "can't" reply), `wrong`
(expected facts missing). Writes a JSON + markdown table to a chosen folder.
Baseline run before any change; numbers to the owner.

**Task 3 (Claude). Solve-it rule and gap `tried`.** `services/agent_router.py`
(the WHEN YOU CANNOT block): replace with the solve-it rule.
`services/argyle_gaps.py`: `report()` and the `report_gap` schema gain
`tried` (short text). Tests: `tests/test_argyle_gaps.py` extended. Eval rerun.

**Task 4 (Codex). Escalate give-ups.** `services/agent_router.py`: when a turn
ends with `report_gap(kind='cannot')` as its only outcome, rerun the turn once
on the heavy pool (`model_pools` heavy order) with a solve-it plan prefix; the
escalated result replaces the reply; the first gap is kept only if the
escalated turn also gives up. Never on voice-speed paths where the caller set
a deadline, never twice, never in propose-only. Logged as
`[agent-escalate] outcome=...`. Tests: new `tests/test_argyle_escalate.py`
with a stubbed `call_gemma_with_fallback` (lite gives up -> heavy composes;
heavy gives up -> one gap; no second escalation).

**Task 5 (Codex). `open_on_phone` + nav app setting + Directions.**
New `services/phone_actions.py`: `build(kind, target, member) -> {kind, label,
url}` for route/call/text/link; routes resolve event id -> location, else
place/address; nav app from the member setting `nav_app`
(`google`|`apple`|`waze`, default google). Tool schema and handler in
`services/agent_tools_v2.py`; the router returns `device_action` beside
`card`. Setting in `services/settings_registry.py` and the Profile dialog
(`static/pwa_shell.js` `pwaOpenProfile`). Argyle home (`static/pwa_home.js`)
and the DM (`static/pwa_argyle.js`) draw one large button. Event details get
Directions through `phone_actions.build('route', ...)`; the Apple-only link in
`services/maps.py` moves onto it. Tests: `tests/test_phone_actions.py`
(unit + TestClient), live check in `tests/test_pwa_argyle_home_live.py`.

**Task 6 (Claude).** Eval rerun, numbers to the owner, capabilities entry,
bump, review (Gemini), `land --piece`.

## Piece 3: glass fluid orb

**Task 7 (Gemini). Rebuild and measure.** Standalone page under
`scratch/orb/` (ignored): the v3 shader rebuilt from the saved clips and
notes; states idle/listening/thinking/speaking; reports ALU count, compile
time, GPU ms/frame at 96 CSS px DPR 2 (6x CPU throttle), stills and a clip.
Owner sees it before wiring.

**Task 8 (Gemini). Wire it in.** `static/argyle_orb.js` gains the WebGL orb
(one shared context, one canvas per orb, pause when hidden, 30/60 fps,
DPR <= 2) with state API `ArgyleOrb.setState(el, state, level)`; still
fallback for no WebGL, reduced motion, Low tier, over budget. Hooks in
`pwa_home.js` and `pwa_argyle.js`. Tests: `tests/test_argyle_orb.py`
extended; live check. Pi measurement on device by the owner.

**Task 9 (Claude).** Look check (light, dark, compact, listening), capabilities
entry, bump, Codex review, final `land`.
