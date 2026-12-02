# Study full coverage: plan

Design: `study-full-coverage.md` (approved 2026-12-02). Base v2.499.1028.
All paths below are under `chauffeur/`. Tests run from `chauffeur/` as plain
scripts with the project venv, `HA_BASE_URL` unset.

## Split

| Task | Maker | What |
|---|---|---|
| 1 | Codex | Store and tables: points, pool questions, per-student question results; card `point_id`; section `topic`; cascades |
| 2 | Codex | Outline step: chunked point list, stable ids, plan screening, bounds |
| 3 | Codex | Build step: bullets/cards/questions per point, coverage check, two tries, caps, rebuild (CARD_RULES 3), daily order |
| 4 | Codex | Allowance: default 20, no upper limit (server, School page, schema, registry text) |
| 5 | Codex | Draw: practice test drawn in code; per-student results; routes; Argyle tools |
| 6 | Gemini | Phone pages: Covers lines, coverage line, New practice test; demo seed and shot |

Jobs: Codex A = tasks 1-4, Codex B = task 5, Gemini C = task 6. Codex work is
reviewed by Gemini; Gemini work is reviewed by Codex.

## Contract (shared by the jobs)

### Tables (`services/storage.py`, beside the other `study_*` tables)

- `study_points`: `{id, unit_id, material_id, topic, text, seq, added_on, hidden, tries}`.
  `tries` = build calls that included this point and left it uncovered.
- `study_questions`: `{id, unit_id, point_id, material_id, style: 'recall'|'why', prompt, answer, added_on, hidden, seq}`.
- `study_question_seen`: `{member_id, question_id, seen_on, right: bool|None}` (one row per member and question; `None` = pending).
- `study_cards`: new field `point_id` (None on old cards).
- `study_sections`: new field `topic` (None on old sections) and `bullet_points: [[point_id, ...], ...]` parallel to `bullets`.
- `study_tests`: new fields `draw: True`, `member_id`, and each question gains `pool_id`, `point_id`, `topic`.

### Store functions (`services/study_store.py`)

```
add_point(unit_id, material_id, topic, text, today=None) -> dict | None
list_points(unit_id, include_hidden=True) -> list            # by seq
update_point(point_id, fields)                               # topic, hidden, tries
add_question(unit_id, point_id, material_id, style, prompt, answer, today=None) -> dict | None
list_questions(unit_id, include_hidden=True) -> list
set_question_hidden(question_id, hidden)
put_question_seen(member_id, question_id, right, today=None)
list_question_seen(member_id, question_ids=None) -> list
save_draw(task_id, member_id, unit_ids, questions, today=None) -> dict   # a study_tests row with draw=True
latest_test(task_id)   # unchanged meaning: newest row (draw or old) by built_on then insertion
```
`add_card` gains `point_id=None`; `add_section` gains `topic=None, bullet_points=None`.
`delete_unit`, `delete_material` and `delete_member_study` cascade to points,
questions and seen rows. Deleting a material hides its points and questions
the same way it hides its cards today.

### Service (`services/study_aids.py`)

```
coverage(unit_id, line=None) -> {
  'points': int, 'covered': int, 'building': int, 'not_covered': int,
  'sheet': CoverLine, 'cards': CoverLine}
CoverLine = {'topics': [{'name': str, 'points': int, 'missing': [str], 'coming_up': bool}], 'gaps': int}
draw_practice_test(task_id, member_id, *, now=None, rng=None) -> dict   # status none|waiting or the saved draw
```
A point counts only when not hidden. Covered = at least one bullet, one
visible card and one visible question. `building` = uncovered with `tries < 2`;
`not_covered` = uncovered with `tries >= 2`. Sheet `missing` = points with no
bullet; cards `missing` = points with no visible card. A topic is `coming_up`
when all its points' materials are past the taught line.

### Routes (`main.py`)

- `GET /api/study/units/{unit_id}`: adds `coverage` (the dict above), and
  each section gains `topic`.
- `GET /api/study/tests/{task_id}`: as today, plus for a draw `covers`
  (CoverLine of the drawn topics, `missing` empty), `pool_size` (int) and
  `small_pool` (pool under 10).
- `POST /api/study/tests/{task_id}/draw` (new, same auth as `/build`): a fresh
  draw, same response shape as the GET. With an empty pool it runs one
  foreground `update_unit` per linked unit and draws again; if still empty it
  returns `{status: 'waiting'|'none', retry_at}` like `/build` does today.
- `POST /api/study/tests/{task_id}/build` stays as an alias of `/draw`, for
  old clients.
- New routes need their tier rule in `services/auth.py`.

## Task 1: store and tables (Codex A)

Files: `services/storage.py`, `services/study_store.py`, `tests/test_study_store.py`.
Write the tests first: add/list/update for points and questions, seen upsert,
`save_draw` and `latest_test` picking the newest draw, cascades on unit,
material and member deletion, and old rows without the new fields still read.

## Task 2: outline step (Codex A)

Files: `services/study_aids.py`, `tests/test_study_generate.py` (new scenarios).

- `_pending(unit_id)` keeps its meaning: material whose text has not been fully
  outlined (`digested_hash != text_hash`). The chunk cursor (`chunk_hash`,
  `chunk_at`) walks long material 12,000 characters at a time.
- One `study_outline` pool call per chunk batch. The payload holds
  `instruction`, `unit`, `course`, `existing_topics` (names) and `materials`
  (`[{id, title, text}]`, the same `_input_materials(whole=True)`). The reply
  is `{topics: [{name, material_id, points: [text]}]}`. The system prompt keeps
  `_GENERATION_SYSTEM`'s subject rules, and asks for every fact and idea the
  chunk covers, each as a self-contained sentence of at most 200 characters.
- `sanitize_outline_output(raw, material_ids, existing_topics)`:
  - topic names are 1 to 80 characters; points are 1 to 200 characters;
  - points pass `is_plan_question`, and plan points are dropped;
  - duplicates by normalised text (`_front`) within the unit are dropped;
  - at most 80 points per call, and the unit holds at most 600 visible points;
  - a topic matching an existing name case-insensitively reuses that name.
- **Changed material.** When a material's text hash changes, its points are
  re-outlined. A returned point whose normalised text matches an existing
  point of that material keeps the existing id (`tries` reset to 0). When that
  material's outline completes, its points that were not returned are hidden,
  along with their questions. Cards on hidden points are hidden too, and their
  ids go into `unit.rebuild_hidden` only during a rebuild, as today.

## Task 3: build step, coverage, rebuild, daily order (Codex A)

Files: `services/study_aids.py`, `services/study_store.py` (`CARD_RULES = 3`),
`tests/test_study_generate.py`, `tests/test_study_aids.py`.

- **Build call** (`study_unit` workflow): up to 25 uncovered visible points
  with `tries < 2`, in seq order. Points on taught material go first, then
  coming-up points.
  - **Payload:** `instruction`, `unit`, `course`, and
    `points: [{id, topic, text, needs: ['bullet'|'card'|'question', ...]}]`.
  - It also carries `existing_cards: {material_id: [front, ...]}`: old cards
    with no `point_id` on those points' materials, to keep word for word where
    they test the point.
  - **Reply:** `{bullets: [{point_id, text}], cards: [{point_id, front, answer}], questions: [{point_id, style, prompt, answer}]}`.
- **`sanitize_build_output`:**
  - `point_id` must be one of the sent points;
  - bullet text is 1 to 300 characters;
  - cards and questions go through `study_check.sanitize_answer` and
    `is_plan_question`;
  - at most 3 cards and 2 questions per point per call;
  - question `style` must be `recall` or `why`;
  - a question prompt is at most 600 characters.
- **Writing the reply:**
  - **Bullets:** each bullet goes into its topic's section (`topic` set, one
    section per topic, created on first bullet). Its point id is appended to
    `bullet_points`. `material_ids` holds the union of its points' materials,
    so Coming up folding keeps working.
  - **Cards:** a card matching an old card front of the same material (via
    `_front`) re-tags that card with `point_id`, keeping its id and reviews.
    Otherwise `add_card(..., point_id=...)` is used, under a unit cap of 1,200
    visible cards.
  - **Questions:** go to `add_question`. A question whose normalised prompt
    already exists on the point is skipped.
  - **Tries:** every sent point that is still uncovered after writing gets
    `tries += 1`.
- **Each `update_unit` makes one AI call:** an outline call when `_pending` is
  non-empty, otherwise a build call when buildable points exist, otherwise
  `nothing new`.
- **`run_daily`:**
  - Units are taken in today's priority order: soonest linked test, then
    oldest pending. Each unit gets `update_unit` repeatedly until it returns
    `nothing new` or the cap, deferral or no-key stops the pass.
  - The automatic weekly `build_practice_test` loop is removed. Practice tests
    are draws now (task 5).
- **Rebuild (`CARD_RULES` 3):**
  - `_start_rebuild` marks materials for re-outline as today.
  - An old card (no `point_id`) of a material is hidden, and its id added to
    `rebuild_hidden`, once that material's outline is complete and none of its
    points is still buildable.
  - Old sections (no `topic`) are deleted once no material in the unit is
    rebuilding and no point is buildable.
  - `rebuild_unit` (the Rebuild cards button) keeps working.
- **Prompt instructions:**
  - "1 to 3 cards per point; 1 to 2 questions per point".
  - "Write a why question when the point has a cause, reason or effect;
    otherwise a recall question."
  - "Practice questions may combine the point with its topic; they must be
    answerable from the point and school-level knowledge."

## Task 4: allowance (Codex A)

Files:

- `services/study_aids.py` `_daily_cap`: the default becomes 20, there is no
  upper limit, the minimum stays 0, and bad values give 20;
- `models/schemas.py`: the default becomes 20;
- `services/settings_registry.py`: the text becomes "default 20, 0 turns
  automatic building off";
- `templates/school.html`: the load clamp, the save clamp and the input's
  `max` lose the 30 limit, and the fallback becomes 20;
- `tests/test_study_generate.py`: the clamp tables change (for example 99
  stays 99, 500 stays 500, and -9 becomes 0).

Then run `python tools/build_tailwind.py` only if template classes changed.

## Task 5: draw, routes, Argyle (Codex B)

Files: `services/study_aids.py`, `services/study_store.py`, `main.py`,
`services/auth.py`, `services/agent_tools_v2.py`, `tests/test_study_aids.py`,
`tests/test_study_routes.py`, `tests/test_study_agent_tools.py`.

- **`draw_practice_test(task_id, member_id, *, now=None, rng=None)`:**
  - **Candidates:** visible pool questions on visible points whose material is
    readable, visible and taught, across `link_test(task)` units.
  - **Size:** 15 when the pool holds at least 15 questions; otherwise the
    whole pool.
  - **Order of picking:** group candidates by topic. Walk topics round-robin,
    in the order of their first point's seq, and take one question per topic
    per round, until the size is reached.
  - **Within a topic,** prefer points not yet used in this draw. Rank each
    question: never seen by this member first, then last `right == False`,
    then the oldest `seen_on`. Break ties with `rng`
    (`random.Random`, injectable for tests).
  - **No repeat:** when the pool has more than 15 questions and the drawn set
    equals the previous draw's set of `pool_id`s, swap the
    lowest-priority pick for the best unpicked question.
  - **Saving:** the draw is stored with `save_draw`. Each question is copied
    with a fresh draw-local `id` (`q1`…), plus `pool_id`, `point_id` and
    `topic`.
- **`record_attempt`:** when the test is a draw, write `put_question_seen`
  for each answered question (right, wrong, or None for pending). Pending
  questions resolved later by `resolve_pending_question` update the seen row.
  Missed questions also send their point's visible cards to box 1, matching
  by `point_id`, with the old material match as the fallback.
- **Routes:** as in the contract. `GET /api/study/units/{id}` adds
  `coverage`.
- **Argyle:**
  - `get_study_aids` includes the coverage counts and topic lists.
  - `make_practice_test` calls `draw_practice_test` for the acting member's
    task.
  - Both keep their auth.
- **Tests:** a TestClient for draw, GET after draw, answer and finish on a
  draw, seen rows written, the alias route, and the auth tiers (child own
  only, parent their children, helper refused). Draw unit tests cover:
  - spread across topics;
  - unseen, then wrong, then oldest;
  - no repeat;
  - a small pool;
  - taught-only questions;
  - hidden points and questions excluded.

## Task 6: phone pages and demo (Gemini C)

Files: `static/pwa_study.js`, `tools/demo_seed.py`, `tools/demo_capture.py`,
`tests/test_study_view_live.py`.

- **Study sheet, Flashcards and practice test** each get one Covers line under
  their heading. The pattern is "Covers: Topic A, Topic B, Topic C, +4 more ·
  1 gap", with at most 3 names before "+N more". Tapping it expands the topic
  list: each topic shows its point count, and missing points are listed under
  their topic. Coming-up topics are marked "coming up".
- **Unit page:** a coverage line, for example "42 points · all covered",
  "42 points · 3 being built" or "42 points · 2 not covered".
- **Practice test:** the button reads **New practice test** and calls
  `/draw`. After an attempt, **Take another** draws again. When
  `small_pool` is set, show "Only N questions so far; more come as the unit
  is taught."
- **Demo seed:** invented points, questions and a draw for the demo unit,
  using the existing invented vocabulary.
- **Demo shot:** add a shot of the unit page with Covers expanded.
- **Live test:** the unit page Covers line, and two draws giving different
  sets.

## Gate (named files only)

`tests/test_study_store.py`, `tests/test_study_generate.py`,
`tests/test_study_aids.py`, `tests/test_study_routes.py`,
`tests/test_study_agent_tools.py`, `tests/test_study_check.py`,
`tests/test_study_state.py`, `tests/test_study_view_live.py`.
