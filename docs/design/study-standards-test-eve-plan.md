# Plan: test-eve check and grade standards

Design: `study-standards-test-eve.md` (approved 2026-12-06). Gemini is out
until 2026-12-08, so Codex implements and Claude jobs review.

## Piece 1: test-eve check

### Task 1 (Codex): back end
- `services/settings_registry.py`: `study_eve_days_before` (int, default 1,
  1..7) and `study_review_questions` (int, default 5, 3..15), section `kids`,
  `page='school'`, `anchor='study'`, next to `study_daily_calls`; add the
  defaults wherever `study_daily_calls` gets its default and clamp.
- `services/study_aids.py`:
  - `shaky_points(member_id, unit_ids) -> list[point]` and
    `test_eve_rows(today, days_before=None, member_ids=None) -> list[dict]`
    (fields per design; tests = `storage.get_kid_tasks` rows with
    `kind == 'test'`, not done, due date in `today+1 .. today+days_before`;
    units via `link_test`).
  - `test_eve_line(row) -> str` (texts exactly as in the design).
  - `short_review(task_id, member_id, n=None, sent_by=None) -> dict`: draw in
    code, no AI call, shaky first then the `draw_or_build` order; stored with
    `study_store.save_draw(...)` plus `kind='review'`, `sent_by`; replaces an
    unstarted review of the same task from the same day; empty pool returns
    `{'status': 'empty', 'message': ...}`.
- `services/study_store.py`: whatever columns `kind`/`sent_by` need on
  `study_tests` (default `None` = existing draws, unchanged behaviour).
- `services/family_digest.py`: `build_household_briefing` gains a `study`
  block `{lines, buttons}` from `test_eve_rows`, only for kids the parent can
  see; `main._send_tomorrow_digests` appends a "Tests coming up" heading +
  lines and posts a chat `card` `{kind: 'study_eve', tests: [{task_id,
  member_id, label, action: 'review'|'pick_unit'}]}`.
- Kid delivery: the review shows as a My Day row and an Argyle DM line to the
  kid, deferred to the morning inside kid quiet hours (reuse the existing kid
  quiet-hours helper).
- Routes in `main.py`: `GET /api/study/test-eve?member_id=` (parent view rows)
  and `POST /api/study/tests/{task_id}/short-review` (parent sends, kid
  starts own). Auth rules in `services/auth.py` (parents/adults for that kid,
  the kid for themselves, never helpers).
- Argyle: `study_test_eve` (read) and `send_short_review` in
  `services/agent_tools_v2.py`, voice-private, sharing the builders.
- Tests first: new `tests/test_study_test_eve.py`; extend
  `tests/test_study_routes.py`, `tests/test_study_agent_tools.py`.

### Task 2 (Codex): pages
- `templates/app.html` chat card renderer: `study_eve` card with Send short
  review / Pick unit buttons (sent state after tap).
- `static/pwa_study.js` + School tab: test-eve rows at the top for parents,
  Short review button beside New practice test for the kid; My Day row
  (`static/pwa_myday.js`) for a sent review.
- School page Study settings: the two new settings.
- `python tools/build_tailwind.py` after class changes.
- Demo shot `study-test-eve` in `tools/demo_capture.py` with seed in
  `tools/demo_seed.py`.
- Tests: node-run tests of the renderers where neighbours do so.

### Task 3 (Claude): piece 1 review, browser check, land

## Piece 2: grade standards

### Task 4 (Codex): grade, state, subject, prompts, standards source
- `members.school_grade`, `school_grade_year`; roll at school-year start;
  setting `school_state`; `school_classes.subject` with name guess.
- Prompt context line in outline and generation prompts.
- `services/standards.py`: Common Standards Project client (key setting
  `standards_api_key`, write-only), link reader + AI split, per-class store.
- Unit matching call, thin-unit standard points, retire on material cover.
- Tests first: `tests/test_study_standards.py`.

### Task 5 (Codex): pages
- Kid profile + School page grade; class subject and standards card (pick,
  link, refresh); unit standards line with remove; settings for state and key.
- Demo shot `study-standards`.

### Task 6 (Claude): piece 2 review, browser check, land

## Later
Task 7: graded tests, after the owner checks what Canvas shows.
