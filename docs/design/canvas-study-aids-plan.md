# Plan: study aids from Canvas modules and scanned worksheets

Design: `docs/design/canvas-study-aids.md` (approved 2026-12-01).
All paths below are under `chauffeur/`. Tests run from `chauffeur/` as plain scripts with
`HA_BASE_URL` unset. Implementers never commit, bump or push.

## Split

- **Codex:** tasks 1–7, the backend (test-first integration work).
- **Gemini:** tasks 8–9, the phone pages and the browser checks.
- **Claude (EM):** the contract (task 0), reviews, the capabilities entry, the bump and landing.
- **Reviews:** each Codex task is reviewed by Gemini or a Claude job, and Gemini's tasks by Codex.

## Contract (task 0, done by EM)

- `services/study_check.py`: the answer shape and the checker interface.
- `tests/test_study_check.py`: its contract tests, red until task 1.
- The module interfaces and HTTP shapes below. Later tasks build against these. Change them only
  in a contract commit by the EM.

### Modules

**`services/study_store.py`** holds the storage for the study tables. The tables are declared
in `services/storage.py` beside `school_classes_table`, and every write runs `deletion.check()`
under `db_lock`.

| Table | Fields |
|---|---|
| `study_units` | `id, member_id, class_key, canvas_course_id, canvas_module_id, name, position, auto_line, hand_line, last_read, status_line, created_at` |
| `study_materials` | `id, unit_id, member_id, source('canvas'\|'scan'), canvas_item_id, canvas_updated, type, title, position, text, text_hash, readable, added_on, hidden, digested_hash` |
| `study_sections` | `id, unit_id, heading, bullets(list), material_ids(list), added_on` |
| `study_cards` | `id, unit_id, material_id, front, answer(dict: study_check shape), added_on, hidden` |
| `study_reviews` | `member_id, card_id, box(1-5), due_on, first_seen, last_status` |
| `study_tests` | `id, task_id, unit_ids(list), questions(list of {id, prompt, answer, material_id}), built_on, material_hash` |
| `study_attempts` | `id, member_id, test_id, taken_at, right, total, missed(list of question ids), pending(list)` |
| `study_test_units` | `task_id, unit_id, by_hand` |

**`services/study_canvas.py`** reads Canvas:
- `read_course(feed, course_id, now=None) -> dict` returns `{'units': n, 'changed_materials': n,
  'status': str}`. It never raises. It applies the same host and token guard as `canvas_courses`.
- `extract_text(content: bytes, mime: str, name: str) -> str | None` handles PDF, DOCX, PPTX and
  plain text.
- `refresh_all(now=None)` is called from the hourly sync. Each current course is read at most
  every 20 hours.

**`services/study_scan.py`** turns worksheet photos into material:
- `read_worksheet(member_id, images: list[{'mime','b64'}]) -> {'title', 'text', 'error'}` makes
  one vision call and writes nothing.
- `save_worksheet(member_id, unit_id, title, text, actor_id) -> material dict`.

**`services/study_aids.py`** covers the taught line, test links, generation, spaced repetition
and progress:
- `taught_line(unit_id) -> {'auto': int|None, 'hand': int|None, 'effective': int|None}`, where
  each value is a material position.
- `link_test(task) -> list[unit_id]` links by Canvas `content_id`. `set_test_units(task_id,
  unit_ids, by_hand=True)`.
- `update_unit(unit_id, *, foreground=False) -> {'status': 'updated'|'nothing new'|'waiting',
  'retry_at'}` makes one Flash call with workflow `study_unit` and the 30k character cap.
- `build_practice_test(task_id, *, foreground=False) -> test dict | {'status': 'waiting', ...}`.
- `run_daily(now=None)` respects the `study_daily_calls` setting.
- `record_card(member_id, card_id, result)` applies the Leitner move. `pending` results do not
  move the card.
- `todays_cards(member_id, limit=30)` returns cards from taught material only, soonest test first.
- `progress(member_id, unit_id) -> {'known', 'learning', 'not_started', 'total'}`.
- `record_attempt(member_id, test_id, results)`. A missed question resets the cards from its
  material to box 1.

### HTTP (all under `/api/study/`; auth rule `(ANY, '/api/study/*', SIGNED_IN, 'lists.kid_tasks')`)

Every route takes `member_id` (the child) and the acting identity in the existing kid-task
pattern. A child reads only their own data, a parent reads their children's, and a helper gets
403.

| Route | Returns |
|---|---|
| `GET /api/study/units?member_id=&class_key=` | `[{id, name, class_key, class_display, test: {task_id, title, due_date}\|null, progress, status_line, due_cards}]` |
| `GET /api/study/units/{id}?member_id=` | `{unit, sections: [{..., coming_up: bool}], cards: [{id, front, answer_kind, choices?, coming_up, hidden}], materials: [{id, title, source, type, readable, coming_up}], line: {...}, progress, tests: [{task_id, title, due_date, test_id?, last_attempt?}]}` |
| `POST /api/study/units/{id}/line` | `{position\|null}` sets or clears the hand line |
| `POST /api/study/units/{id}/update` | `{status, retry_at?}` (Update now, foreground) |
| `POST /api/study/units` | `{member_id, class_key, name}` makes a hand-made unit |
| `GET /api/study/cards/today?member_id=` | `[{id, unit_id, front, answer_kind, choices?}]` |
| `POST /api/study/cards/{id}/answer` | `{given}` returns the check result (`study_check` shape), recorded |
| `POST /api/study/cards/{id}/hide` | `{hidden: bool}` |
| `GET /api/study/tests/{task_id}?member_id=` | `{test_id, questions: [{id, prompt, answer_kind, choices?}], built_on, last_attempt}` or `{status: 'waiting'\|'none'}` |
| `POST /api/study/tests/{task_id}/build` | builds the practice test (foreground) |
| `POST /api/study/tests/{test_id}/answer` | `{question_id, given}` returns the check result |
| `POST /api/study/tests/{test_id}/finish` | `{results: [{question_id, status}]}` stores the attempt and returns it |
| `POST /api/study/tests/{task_id}/units` | `{unit_ids}` sets the test's units by hand |
| `POST /api/study/worksheet/read` | multipart: 1–6 photos plus `member_id`; returns `{title, text, error}` |
| `POST /api/study/worksheet/save` | `{member_id, unit_id, title, text}` |
| `PATCH`, `DELETE /api/study/materials/{id}` | rename, move or delete a scan |

Correct answers never travel with a question. The client gets `answer_kind` and `choices` only;
the check result reveals `correct` and `why`.

## Tasks

| # | Task | Maker | Files | Tests first |
|---|---|---|---|---|
| 1 | Answer checking | codex | `services/study_check.py` | `tests/test_study_check.py` (exists) |
| 2 | Study storage | codex | `services/storage.py` (tables), `services/study_store.py` | `tests/test_study_store.py` |
| 3 | Canvas module reading + text extraction | codex | `services/study_canvas.py`, `services/canvas_courses.py` (docstring), `services/ics_sync.py` (hook) | `tests/test_study_canvas.py` (mocked HTTP; fixture PDF/DOCX/PPTX built in the test) |
| 4 | Taught line, test links, spaced repetition, progress, attempts | codex | `services/study_aids.py` | `tests/test_study_aids.py` |
| 5 | Generation: unit updates, practice tests, daily run, budget setting | codex | `services/study_aids.py`, `services/settings_registry.py` | `tests/test_study_generate.py` (mocked pool) |
| 6 | Worksheet scan | codex | `services/study_scan.py` | `tests/test_study_scan.py` |
| 7 | Routes, auth, Argyle tools, digest line, My Day row | codex | `main.py`, `services/auth.py`, `services/agent_tools_v2.py`, kid digest | `tests/test_study_routes.py`, `tests/test_study_agent_tools.py` |
| 8 | Phone pages: Units, unit page, cards, practice test, Add worksheet, Study on the test sheet | gemini | `static/pwa_school.js` (or a new `static/pwa_study.js`), `templates/app.html` as needed, Tailwind rebuild | `tests/test_study_view_live.py` (Chromium) |
| 9 | Demo shots | gemini | `tools/demo_seed.py`, `tools/demo_capture.py` | `tests/test_demo_capture.py` still passes |

At landing (EM): the `system_capabilities.md` entry, `tools/bump_version.py`, and memory.

## Neighbour tests (gate, named)

`tests/test_kid_tasks.py`, `tests/test_school_detail.py`, `tests/test_planner_intake.py`,
`tests/test_kid_task_hand_path.py`, `tests/test_school_parent.py`, plus every new
`tests/test_study_*.py`.
