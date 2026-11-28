# Presentation boards slice 2: boards you answer — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the implementers are Codex and Gemini through the Product Hub launcher (see "Who builds what"); they do not commit.

**Goal:** People answer a board: Like and Drop, Keep into a shared tray, Find more and More like this rounds on the same board (with Ask a parent), Make my own copy, Combine boards, Buy this look as a checklist, and a photo viewer; one board per goal with honest counts.

**Architecture:**
- `services/boards.py` gains one version-checked writer (`boards.update`). Every board action goes through it and returns the fresh view. Routes return 409 on a stale version.
- A mission carries `board_id`. Its first `present` creates the board, and every later `present` appends a round. Find more launches a mission with `board_id` set through `boards.start_round`, outside the mission launch cap, against its own daily allowance.
- The view grows the contract v3 keys (poll, keeps, search state, rounds, combine targets, purchase). The sheet and card render them through the existing builders in `static/board_sheet.js` and `templates/app.html`.

**Tech Stack:** FastAPI, SQLite JSON doc tables (`storage.boards_table` under `storage.db_lock`), the mission engine (`services/missions.py`, `services/planned.py`), the action-proposal rail (`services/chat_actions.py`), vanilla JS with data attributes, precompiled Tailwind, node-run JS tests, Playwright demo shots.

**Spec:**
- `docs/superpowers/specs/2026-11-27-presentation-boards-design.md` section 7 (minus book and contact, which are slice 3).
- `docs/superpowers/specs/2026-11-28-boards-slice-2-amendments.md` (all of it; it wins where they differ).
- `docs/superpowers/specs/2026-11-28-boards-search-first-design.md` for the v2 item fields.

## Who builds what (the Claude / Codex / Gemini split)

| Task | Owner | Worktree / branch | Why this owner |
|---|---|---|---|
| 1. Contract v3: view keys, fixture, copy constants | **Claude** | `Chauffeur-boards-slice2` / `boards-slice2` | contract-first seam |
| 2. Board writes: react, keep, restore, routes, `can`, single-flight images | Codex | `../Chauffeur-slice2-server` / `slice2-server`, from Task 1 | server, test-first |
| 3. One board per mission, rounds append, honest counts | Codex | same, continued | engine integration |
| 4. Find more: allowance, Ask a parent, rounds, agent tools | Codex | same, continued | engine plus proposals |
| 5. Copy, Combine, Buy checklist | Codex | same, continued | data moves, provenance |
| 6. Sheet controls: poll, Keep, tray, Dropped, Find more states, menu, Buy | Gemini | `../Chauffeur-slice2-ui` / `slice2-ui`, from Task 1 | visual work, drives Chromium |
| 7. Photo viewer, search footer fix, demo shots | Gemini | same, continued | visual work |
| 8. Merge, served-app run, look checks, cost, side-by-side, landing | **Claude** | `boards-slice2` | reviews, browser checks, landing |

- **Order.** Task 1 first. Then Tasks 2 to 5 (one Codex job, in order) and Tasks 6 to 7 (one Gemini job) run in parallel against the v3 fixture.
- **Reviews.**
  - Each implementer job gets an independent review (diff file, brief, report).
  - Fix rounds go back to the same implementer (`--resume-last` for Codex, `--conversation <id>` for Gemini) and end with a scoped re-review.
- **Reports.** Implementers write `.work/<job>-report.md` in their worktree: what changed, tests run with output, and a `## Hub updates` section.
- **Landing.** One landing after both jobs merge. Controls without routes, or routes without controls, would ship a half board.
- **When work starts:**

  ```
  hub_note.py --project chauffeur --kind started --title "Boards slice 2" --likely 2d --worst 4d --branch boards-slice2 --by claude
  ```

## Global Constraints

- **Tests.**
  - Run from `chauffeur/` as plain scripts with `HA_BASE_URL` unset, using `E:/repositories/Chauffeur/venv/Scripts/python.exe`.
  - Gates are the explicit files each task names, run in parallel. Never select by word match, and never run the whole suite.
  - Style: `from harness import check`, `scenario_*` functions, monkeypatch by assignment restored in `finally`, a TestClient run for every route.
- **No live network or model in tests.** Missions run with the faked web layer used by `tests/test_find_options.py` and a scripted planner.
- **Every write** takes the board `version` and returns `409` with `{"message": "The board changed; look again.", "board": <fresh view>}` on a stale one. A successful write bumps `version` by 1 and `updated_at`.
- **Who** (boards spec 7.1, amendments 4):
  - See = `boards.can_see`.
  - React, keep, restore, find more, copy and combine = anyone who can see (combine: both boards).
  - Buy = parents only, and only when `commit == 'buy'`.
  - A control the viewer cannot use is not drawn, and the server refuses it anyway (403, or 404 when the viewer cannot see).
- **Copy, verbatim (Task 1 puts these in `boards_contract`):**
  - Find more states:
    - `"Find more"`
    - `"Ask a parent for more"`
    - `"Find more (over today's limit)"`
    - `"Finding more…"`
    - `"Asked a parent"`
  - Over-limit confirm: `"Today's {n} rounds are used. Run one more?"`
  - Approval card: `"{Name} wants more {noun} for {title}"` with buttons Approve / Not now.
  - New-round card: `"{n} more {noun}"`, plus `" around your kept {roles}"` when the tray holds items. Roles are lowercase and joined with `", "` and `" and "`.
  - Dropped fold: `"Dropped ({n})"`; to undo: `"Bring back"`.
  - Copy: `"Make my own copy"`, `"Copied from: {title}"`.
  - Combine:
    - menu item `"Combine with…"`
    - round note `"From {source title}"`
    - source card `"Combined into {target title}"`
  - Single-item refusal: `"Each option on this board is a full set; add the pieces that go with it."`
  - Buy: `"Buy this look"` (several slots) or `"Buy this"` (one slot); thread line `"{Name} chose {option title} to buy."`
  - Photo viewer button: `"Open at {store}"`.
  - Search footer label: `"Searched on Google"`.
  - Count lines:
    - several slots: `"{n} {noun} · {m} pieces: {c} checked on the store page, {u} from search only."`
    - one slot or compare: `"{n} {noun}: {c} checked on the store page, {u} from search only."`
- **Allowance.** New setting `board_rounds_per_day`, default 6, household-wide, in `settings_registry.py` next to `mission_cap_finds`. It is counted on a day key `board_rounds:<YYYY-MM-DD>` in app_state, using the same pattern as `mission_calls:<date>` in `start_mission_for`. Rounds never touch `mission_cap_launch`. Rounds also respect `web_research_cap`.
- **Settings** go in `settings_registry.py`, `models/schemas.py`, `templates/components/missions_settings.html` and `missions_page.html` (defaults and clamps), never `config.html`.
- **UI.**
  - Data attributes only; no `onclick` with interpolated ids.
  - No `alert`, `confirm` or `prompt`: use `promptConfirm`, `promptInput` and `showGlobalAlert`.
  - Rerun `python tools/build_tailwind.py` after class changes.
  - Vendored Alpine `:disabled` bindings coerce with `!!`.
- **Compatibility.** A stored slice-1 or v2 board (no `card_messages`, no `purchase`, empty `reactions`) renders exactly as today.
- **Every new route** gets a row in `services/access_readers.py`. Every new agent tool gets a reader row, a schema, a handler and a hand path.
- **Implementers** do not bump `chauffeur/config.yaml` and do not commit.

## Review Focus

1. **Two people keep different items on the same slot at the same moment.** Expected: the second write gets 409 with the fresh board; the sheet re-renders, shows "The board changed; look again." and nothing is lost. Test: Task 2 `scenario_concurrent_keep_second_gets_409_with_fresh_view`.
2. **A round is still running when its board is combined into another.** Expected: the round's `present` lands on the target board as a new round, never on a deleted board and never as a new board. Test: Task 5 `scenario_live_round_lands_on_combine_target`.
3. **A kid taps Ask a parent twice, then both parents tap Approve.** Expected: one pending proposal per board and kid; exactly one round runs. Test: Task 4 `scenario_ask_a_parent_is_one_proposal_and_one_round`.
4. **A kept item is older than 24 hours when a round starts.** Expected: one re-check of price and availability for that page (reusing `page_checks` within 24 h), and the tray shows the new price. Test: Task 4 `scenario_stale_kept_item_rechecked_once`.
5. **The source project of a copied board is deleted.** Expected: the copy keeps its options, lookups and photos. Test: Task 5 `scenario_copy_survives_source_project_delete`.

---

### Task 1: Contract v3 — Claude

**Files:**
- Modify: `chauffeur/services/boards_contract.py`
- Create: `chauffeur/tests/fixtures/board_view_v3.json`, `chauffeur/tests/fixtures/make_board_view_v3.py`
- Modify: `chauffeur/tests/test_board_contract.py`

**Interfaces — Produces (in `boards_contract.py`):**
- `VIEW_KEYS_V2 = VIEW_KEYS` (frozen as is). `VIEW_KEYS = VIEW_KEYS_V2 | {'search', 'rounds', 'combine_with', 'purchase', 'dropped_count'}`.
- `OPTION_KEYS` gains:
  - `'poll'`: `{'like': [first names], 'drop': [first names]}`;
  - `'mine'`: `'like' | 'drop' | None`;
  - `'dropped'`: bool, true when any drop reaction exists.
- `CAN_KEYS = {'react', 'keep', 'find_more', 'copy', 'combine', 'commit'}`, with real values per viewer.
- `SEARCH_KEYS = {'state', 'label', 'used', 'cap', 'note', 'link'}`.
  - `SEARCH_STATES = ('room', 'over_child', 'over_adult', 'asked', 'live', 'off')`.
  - `SEARCH_LABELS`: state to label, with the five labels from Global Constraints and `off` = None.
  - `note` and `link` are set only for `off` with a parent viewer.
- `ROUND_KEYS = {'index', 'note', 'started_at', 'by_name', 'live'}`.
- `COMBINE_KEYS = {'id', 'title'}`.
- `PURCHASE_KEYS = {'option_id', 'by_name', 'at'}`; `purchase` is None or that dict.
- `copied_from`: None or `{'title', 'board_id', 'project_id'}`, where the ids are None when the viewer cannot see the source.
- Copy constants for every string in Global Constraints, as named constants:
  - `STALE`, `FIND_MORE_CONFIRM`, `ASK_CARD`, `ROUND_CARD`, `ROUND_CARD_KEPT`, `DROPPED_FOLD`, `BRING_BACK`, `COPY_LABEL`, `COPIED_FROM`, `COMBINE_LABEL`, `COMBINE_ROUND_NOTE`, `COMBINED_INTO`, `SINGLE_ITEM_REFUSAL`, `BUY_LOOK`, `BUY_ONE`, `BUY_LINE`, `OPEN_AT`, `SEARCHED_ON_GOOGLE`, `COUNT_LINE_SETS`, `COUNT_LINE_ONE`;
  - `str.format` placeholders as written there.

**The fixture holds:**
- a multi-slot board with two rounds (the second round with a new slot role "Dress"), one option liked by two people and one dropped;
- a keep on two slots;
- `search.state 'over_child'`;
- a `combine_with` entry and a `purchase`;
- a v2 search-only item;
- hostile strings in a round note and a poll name.

- [ ] **Step 1:** Add these scenarios to `test_board_contract.py`, each asserting key sets, enums and copy constants against the JSON:
  - `scenario_v3_fixture_matches_keys`
  - `scenario_v3_search_states_have_labels`
  - `scenario_v3_copy_constants_format`
  - `scenario_v2_fixture_still_valid`
- [ ] **Step 2:** Run `tests/test_board_contract.py`. Expected: FAIL (missing constants and fixture).
- [ ] **Step 3:** Add the constants, update the docstring (cite the amendments spec), and generate the fixture.
- [ ] **Step 4:** Run `tests/test_board_contract.py`. Expected: all scenarios pass.
- [ ] **Step 5:** Commit on `boards-slice2`. Write `.work/server-brief.md` (Tasks 2 to 5) and `.work/ui-brief.md` (Tasks 6 to 7), create both worktrees from this commit, and launch both through the hub launcher.

### Task 2: Board writes, routes, `can`, single-flight images — Codex

**Files:**
- Modify: `chauffeur/services/boards.py`, `chauffeur/main.py` (next to `project_board`, L6855), `chauffeur/services/access_readers.py`
- Create: `chauffeur/tests/test_board_answers.py`
- Modify: `chauffeur/tests/test_board_routes.py`, `chauffeur/tests/test_boards.py`

**Interfaces — Produces (in `boards.py`):**
- `class Stale(Exception)`, carrying `.board` (the current record).
- `update(board_id: str, version: int, change: Callable[[dict], None]) -> dict`:
  - under `storage.db_lock`, after `deletion.check()`;
  - raises `Stale` on a version mismatch and `KeyError` on a missing board;
  - bumps `version` and `updated_at`; returns the stored record.
- `react(board, viewer, option_id, reaction: 'like'|'drop'|None, version) -> dict`: per-member toggle in `reactions[option_id][member_id]`.
- `restore(board, viewer, option_id, version) -> dict`: removes every drop on that option.
- `keep(board, viewer, item_id, keep: bool, version) -> dict`:
  - multi-slot options boards: one item per slot in `keeps`, a new keep replacing the old one;
  - one-slot, compare and list boards: `shortlist`.
- `refresh_cards(board) -> None`: rewrites every message id in `board.get('card_messages', [])` with `storage.update_chat_message_card(mid, card(board))`, so the kept count stays current (boards spec 6.4). It is called after every keep, round and combine. Task 3 fills `card_messages`.
- `view(board, viewer)` fills the v3 keys:
  - `poll` uses first names from `storage` members;
  - `can` comes from the rules in Global Constraints;
  - `search`, `rounds`, `combine_with` and `purchase` use stubs that Tasks 4 and 5 replace. The stubs are `{'state':'off', ...}`, the stored rounds, `[]` and `board.get('purchase')`.
- `image_bytes` single-flight: a module dict of `threading.Event` keyed `(board_id, lookup_id)`. The first miss fetches; concurrent misses wait up to 20 s, then read the cache file.
- **Routes** (all `POST`, JSON body, return `{'status':'success','board': view}`):
  - `/api/projects/{project_id}/boards/{board_id}/react` `{option_id, reaction, version}`
  - `.../keep` `{item_id, keep, version}`
  - `.../restore` `{option_id, version}`
  - They go through `_board_for_actor`. A `Stale` maps to 409 with the `STALE` message and the fresh view.

- [ ] **Step 1: Write failing tests in `test_board_answers.py`:**
  - `scenario_react_toggles_per_person_and_poll_shows_first_names`
  - `scenario_drop_folds_for_everyone_and_restore_clears_drops`
  - `scenario_keep_replaces_within_slot_and_shortlist_on_single_slot`
  - `scenario_concurrent_keep_second_gets_409_with_fresh_view` (Review Focus 1)
  - `scenario_kid_can_react_and_keep_on_parents_household_board`
  - `scenario_child_gets_404_on_parents_only_board_writes`
  - `scenario_can_flags_follow_role_and_commit`: `commit` is true only for a parent on a `buy` board.
  - `scenario_two_concurrent_image_misses_fetch_once`: stub `page_lookup.fetch` to count calls and sleep 0.2 s; two threads; one fetch.
- [ ] **Step 2:** Run `tests/test_board_answers.py`. Expected: FAIL.
- [ ] **Step 3:** Implement the interfaces above, with the access_readers rows (`4.1-signed-in`, `projects.can_see`).
- [ ] **Step 4:** Run the gate in parallel. Expected: all exit 0.
  - `test_board_answers`, `test_boards`, `test_board_routes`, `test_board_contract`, `test_access_register` (only the new rows must be clean; the known baseline failures stay as they are)

### Task 3: One board per mission, rounds append, honest counts — Codex

**Files:**
- Modify: `chauffeur/services/missions.py` (present branch L1888-1933, `_board_count_summary` L1492, planner prompt L187-205), `chauffeur/services/boards.py`, `chauffeur/services/planned.py` (L682)
- Modify: `chauffeur/tests/test_mission_present.py`, `chauffeur/tests/test_boards.py`

**Interfaces — Produces:**
- Missions carry `board_id` (set with `storage.update_mission`).
- `boards.build_from_present(action, mission, board: dict | None = None)`:
  - with `board`, it also accepts records whose lookup ids are kept items on that board (`keeps` and `shortlist`);
  - it maps the action's slots to board slots by case-insensitive role, adding new roles with new slot ids;
  - it refuses a single-item option on a multi-slot board with `SINGLE_ITEM_REFUSAL`;
  - options are stamped `round = len(board['rounds'])`.
- `boards.append_round(board_id: str, fields: dict, mission: dict) -> dict`:
  - appends options and new slots;
  - appends a round `{mission_id, started_by, started_at, note, kept_at_start}`;
  - the write is version-safe (retries `Stale` once by re-reading).
- `boards.drop_wrong_counts(summary: str, board: dict) -> str`:
  - split sentences on `(?<=[.!?])\s+`;
  - in each sentence, a number (digits, or the words one to twenty) followed within three words by the board noun, its singular, `options`, `items` or `pieces` is a count claim;
  - a claim that disagrees with the option count (noun, singular, options) or the item count (items, pieces) removes its sentence.
- `boards.count_line(board)` uses `COUNT_LINE_SETS` / `COUNT_LINE_ONE` and returns `''` when no item is checked.
- Present branch:
  - when `mission['board_id']` names a live board, `append_round` replaces `create`;
  - otherwise `create`, then set `mission.board_id`;
  - every stage's `found` gets the same board id;
  - the summary passes through `drop_wrong_counts` before `_board_count_summary`;
  - the first board card's chat message id is stored in `board['card_messages']`;
  - an appended round rewrites those cards (`storage.update_chat_message_card`) and posts one new-round card.
- Planner prompt adds the sentence: "A board belongs to the whole mission: a later present adds its options to the same board."

- [ ] **Step 1: Write failing tests:**
  - `scenario_two_work_stages_one_board_two_rounds` (test_mission_present): planned mission, two WORK stages each presenting; one board, two rounds, both stages' `found` equal, one card rewritten plus one round card.
  - `scenario_round_adds_dress_slot_and_keeps_existing_slots` (test_boards)
  - `scenario_single_item_round_option_refused_then_text_on_third` (test_mission_present)
  - `scenario_summary_wrong_count_sentence_removed`: "Found six black dresses. Pair with tights." over a 3-option board becomes "Pair with tights."; "Three looks from $108." over 3 options is kept (test_boards).
  - `scenario_count_line_sets_and_single_slot_wording`, with the exact strings from Global Constraints (test_boards).
  - `scenario_slice1_board_without_card_messages_still_appends` (test_boards)
- [ ] **Step 2:** Run both files. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Gate, in parallel: `test_mission_present`, `test_boards`, `test_planned_missions`, `test_find_options`, `test_board_contract`. Expected: all exit 0.

### Task 4: Find more, allowance, Ask a parent, agent tools — Codex

**Files:**
- Modify:
  - `chauffeur/services/boards.py`
  - `chauffeur/services/missions.py` (`launch` L2026)
  - `chauffeur/services/agent_tools_v2.py` (beside `board_view` L4165; `start_mission_for` L2138)
  - `chauffeur/services/agent_router.py` (system prompt near L234)
  - `chauffeur/services/chat_actions.py`
  - `chauffeur/services/settings_registry.py`, `models/schemas.py`
  - `templates/components/missions_settings.html`, `missions_page.html`
  - `main.py`, `access_readers.py`, `voice_tools.py` (TOOLS)
- Create: `chauffeur/tests/test_board_rounds.py`
- Modify: `chauffeur/tests/test_settings_registry.py` (only if its hand-control check needs the new key listed)

**Interfaces — Produces:**
- `missions.launch(..., board_id: str = None, count_launch: bool = True)`. With `count_launch=False` the launch cap is neither checked nor counted.
- `boards.search_state(board, viewer) -> dict`, with the `SEARCH_KEYS` and this precedence:
  1. `off`: missions off, no pro key, or `web_research_cap` spent. A parent viewer gets `note` naming the switch and `link` to the setting's page and anchor from `settings_registry`.
  2. `live`: a round mission on this board is in `missions.LIVE`.
  3. `asked`: a pending `board_round` proposal from this viewer.
  4. `room`: under the allowance.
  5. `over_child`: the viewer is a child.
  6. `over_adult`: anyone else.
- `boards.round_goal(board, note: str, anchor_option_id: str | None) -> str`. It composes, in order:
  - the board's `ask`;
  - `"Each option on this board is " + ("a complete set: " + slot roles joined if several slots else "one " + singular noun) + "."`;
  - locked kept items (title, store, price, url);
  - open slots;
  - liked and dropped option titles as signals;
  - the anchor option's items for More like this;
  - the note.
- `boards.start_round(board, viewer, note='', anchor_option_id=None, over_limit=False) -> dict`:
  - refuses per `search_state`;
  - `over_adult` needs `over_limit=True`;
  - `over_child` creates the proposal instead and returns `{'status':'asked'}`;
  - creates a thread when `board['thread_id']` is empty;
  - re-checks kept lookups older than 24 h through `page_lookup.look_up_page`, which reuses `page_checks` (Review Focus 4);
  - increments the day counter;
  - calls `missions.launch(goal, origin_kind='thread', origin_ref=thread_id, created_by=viewer id, board_id=board id, count_launch=False)`;
  - returns `{'status':'started','mission_id'}`.
- Chat action type `'board_round'`:
  - `create_action_proposal('board_round', ASK_CARD.format(...), {'board_id','note','anchor_option_id','requester_id'}, created_by_member_id=kid, extra_allowed=frozenset({'board_round'}))`;
  - one pending proposal per board and requester;
  - the `_execute` branch calls `start_round(..., over_limit=True)` once (idempotent on the proposal id);
  - `ACTION_LABELS` entry; dismiss label "Not now".
- Route `POST .../find_more` `{note?, anchor_option_id?, over_limit?, version}` returns `{'status', 'board'}`.
- `boards.for_conversation(focus_key: str, viewer, hint: str = '') -> tuple[dict | None, float | None]` returns the board and the time it was last shown in this conversation. Order (amendments section 2):
  1. a board in the viewer's reach whose title matches `hint` words;
  2. the board on the newest chat message in the conversation `focus_key` names that carries a `board` card, a mission-done card with `boards`, or a round card;
  3. the board of the focused thread.

  It never relies on focus alone; `can_see` is checked for the viewer and for every `subjects.channel_humans(focus_key)` member. `board_view`'s existing resolution moves onto it.
- Agent tools, each with schema, handler and reader row, resolving through `for_conversation` (`board_id` wins when given):
  - `board_find_more(board_id=None, note='', anchor_option_id=None)`
  - `board_keep(board_id=None, item='')`: `item` is an id or title words; an ambiguous match returns the candidates.
- `start_mission_for(..., new_goal: bool = False)`: when `for_conversation` finds a board shown within 7 days and `new_goal` is false, it returns `{'status':'board','board_id','message':'"{title}" is on a board in this chat. For more or different options on it call board_find_more with their words as the note; for an unrelated goal call start_mission_for again with new_goal=true.'}`.
- Router: each turn whose conversation has a board shown within 7 days adds one context line, `Board in this chat: "{title}" ({n} {noun}). For more or different options on it use board_find_more.` The system prompt adds: "When the person asks for more, other or different options for a board in this chat, call board_find_more with their words as the note."

- [ ] **Step 1: Write failing tests in `test_board_rounds.py`:**
  - `scenario_find_more_appends_round_and_leaves_launch_cap_untouched`
  - `scenario_round_goal_names_shape_keeps_and_note` (asserts "a complete set", the kept title, the note "dress options")
  - `scenario_search_states_each_reachable`: room, over_child, over_adult (needs `over_limit`), asked, live, off with a parent note and a child seeing no note.
  - `scenario_ask_a_parent_is_one_proposal_and_one_round` (Review Focus 3)
  - `scenario_stale_kept_item_rechecked_once` (Review Focus 4)
  - `scenario_find_other_options_same_in_argyle_dm_and_project_thread`: run the same scripted turn ("find other options", the model calls `board_find_more` with no id) in the parent's Argyle DM, where the board card arrived and no focus is set, and in the project thread. Both make one round on the same board, with zero new boards and zero new missions.
  - `scenario_for_conversation_order_hint_then_newest_card_then_focus`, including a mission-done card naming a board and a focus that is expired.
  - `scenario_start_mission_for_with_recent_board_points_to_find_more_unless_new_goal` (in the DM and the thread; a board last shown 8 days ago does not trigger the guard)
  - `scenario_router_context_line_names_the_chat_board`
  - `scenario_board_keep_tool_matches_title_words_and_lists_ambiguity`
  - `scenario_more_like_this_uses_anchor_items`
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Replace the Task 2 `search` stub in `view`.
- [ ] **Step 4:** Gate, in parallel: `test_board_rounds`, `test_board_answers`, `test_mission_present`, `test_planned_missions`, `test_settings_registry`, `test_argyle_gaps`, `test_board_contract`. Expected: all exit 0.

### Task 5: Copy, Combine, Buy checklist — Codex

**Files:**
- Modify: `chauffeur/services/boards.py`, `chauffeur/services/projects.py` (`add_step` L545, `STEP_EDITABLE` L16, `rows` L1625), `chauffeur/services/deletion.py` (L462), `chauffeur/services/agent_tools_v2.py`, `main.py`, `access_readers.py`
- Create: `chauffeur/tests/test_board_copy_combine.py`

**Interfaces — Produces:**
- `boards.copy_to_private(board, viewer) -> dict` (the new board):
  - creates a private project owned by the viewer through `projects.create`, with the audience a person's own private project gets there;
  - deep-copies options, keeps, shortlist, reactions and rounds;
  - sets `copied_from = {'board_id','project_id','title'}` and `thread_id=None`;
  - copies the image cache directory;
  - runs no search.
- `boards.combine(into_board, source_board, viewer, into_version, source_version) -> dict`:
  - Refusals: same project only, same layout only, the viewer must pass `can_see` on both.
  - Each source round is appended with note `COMBINE_ROUND_NOTE`.
  - Source keeps fill the target's empty slots; target keeps win. The returned `left_behind` lists the source keeps not carried.
  - Reactions and image cache files move.
  - Missions whose `board_id` is the source are repointed to the target (Review Focus 2).
  - Source card messages are rewritten to `COMBINED_INTO`, opening the target, and the source board is removed.
- `view()['combine_with']` lists boards in the same project with the same layout that the viewer can see, excluding this one.
- `boards.buy(board, viewer, option_id, version) -> dict`:
  - parents only, `commit == 'buy'`;
  - sets `purchase`;
  - posts `BUY_LINE` to the board's thread;
  - adds one project step per item: title `"Buy {item title}"`, a new step field `link` (the item url), `needs` = `"{store} · {price}"`;
  - a second Buy on the same option is a no-op.
- `projects.STEP_EDITABLE` gains `'link'`. `projects.rows` emits a step's `link`.
- Routes: `POST .../copy {}`, `POST .../combine {source_id, version, source_version}`, `POST .../buy {option_id, version}`.
- Agent tool `board_combine(board_id=None, into='')`, where `into` is a board id or title words in the same project.
- `deletion.surviving_lookup_ids` and `surviving_find_mission_ids` already count every board. Confirm a copy keeps its lookups when the source project is deleted (Review Focus 5).

- [ ] **Step 1: Write failing tests in `test_board_copy_combine.py`:**
  - `scenario_copy_is_private_project_with_tray_and_no_mission`
  - `scenario_copy_survives_source_project_delete` (Review Focus 5)
  - `scenario_combine_moves_rounds_keeps_reactions_images_and_removes_source`
  - `scenario_combine_conflicting_keep_target_wins_and_left_behind_listed`
  - `scenario_combine_refuses_other_layout_other_project_and_stale_versions`
  - `scenario_live_round_lands_on_combine_target` (Review Focus 2)
  - `scenario_board_combine_tool_resolves_title_words`
  - `scenario_buy_is_parent_only_adds_linked_steps_once`
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Replace the Task 2 `combine_with` and `purchase` stubs.
- [ ] **Step 4:** Gate, in parallel: `test_board_copy_combine`, `test_board_answers`, `test_board_rounds`, `test_boards`, `test_board_routes`, `test_projects` (if present, else `test_project_rows`), `test_deletion`, `test_board_contract`. Expected: all exit 0. Name in the report any file that does not exist.

### Task 6: Sheet controls — Gemini

**Files:**
- Modify: `chauffeur/static/board_sheet.js`, `chauffeur/templates/components/board_sheet.html`, `chauffeur/templates/app.html` (`renderBoardCard` L5833), `chauffeur/templates/components/projects_admin.html` (step `link`)
- Modify: `chauffeur/tests/test_board_sheet_render.py`

**Interfaces — Consumes:**
- The v3 fixture (`tests/fixtures/board_view_v3.json`).
- The Task 2/4/5 routes, by path and body as written in those tasks. Every POST sends `version`. A 409 re-renders from `board` and shows `STALE` through `showGlobalAlert`.

**Produces (render functions, node-testable):**
- `boardPollHtml(option)`: Like and Drop toggles (`data-board-react="like|drop"`, `data-option-id`, `aria-pressed` from `mine`) and the poll line ("♥ Kid · ♥ Parent").
- `boardKeepToggleHtml(item, view)`: `data-board-keep`, `data-board-item-id`, `aria-pressed`. Drawn only when `can.keep`.
- `boardTrayHtml(view)`: fills `data-board-tray-slot`, one tile per kept slot, or the shortlist.
- Dropped options sit after the swipe behind `DROPPED_FOLD`; each has `BRING_BACK` (`data-board-restore`).
- `boardFindMoreHtml(view)`: one control whose label, disabled state and tap follow `search.state`:
  - `room` posts;
  - `over_adult` asks `promptConfirm(FIND_MORE_CONFIRM)`, then posts with `over_limit`;
  - `over_child` posts (the server creates the proposal);
  - `live` and `asked` are disabled;
  - `off` draws no button, and a parent sees `note` with `link`.
  - A long-press or a secondary "Add a note" opens `promptInput` for the note.
  - "More like this" sits on each option (`data-board-more-like`).
- Sheet menu (`data-board-menu`):
  - `COPY_LABEL` when `can.copy` and the project is not private;
  - `COMBINE_LABEL` listing `combine_with`, with `promptConfirm` naming both boards;
  - after a copy or combine, the sheet opens the resulting board.
- Buy: `BUY_LOOK` / `BUY_ONE` on an option when `can.commit`; after `purchase` it shows the chosen state.
- `copied_from`: the line `COPIED_FROM` is a link only when ids are present.
- When a refresh shows a round that was not there before, the swipe opens on the first option of the newest round (boards spec 7.3).
- Card: the kept count and the round note come from the card; there is no new card kind.

- [ ] **Step 1:** Add node-run scenarios to `test_board_sheet_render.py`:
  - one per control state above;
  - `scenario_v3_hostile_strings_escaped`;
  - `scenario_no_control_without_can`;
  - `scenario_409_rerenders_and_alerts`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement within `docs/ui_design_guide.md`, then rebuild Tailwind.
- [ ] **Step 4:** Gate, in parallel: `test_board_sheet_render`, `test_board_contract`, `test_template_js` (only the board files must parse; the baseline house parse failures stay). Then capture 390 px and admin-width shots of the v3 fixture to `.work/shots/` and look at them.

### Task 7: Photo viewer, search footer fix, demo shots — Gemini

**Files:**
- Modify: `chauffeur/static/board_sheet.js` (`boardHeroHtml` L135, `boardSearchFootersHtml` L502, `boardSheetBindEvents` L743), `board_sheet.html`
- Modify: `chauffeur/tools/demo_seed.py` (`seed_board` L980), `chauffeur/tools/demo_capture.py` (`SHOTS`/`OPT_IN_SHOTS` L36-41, `SURFACE_LABELS`, readiness JS ~L190, run block ~L964)
- Modify: `chauffeur/tests/test_board_sheet_render.py`, `chauffeur/tests/test_demo_capture.py`

**Produces:**
- Hero tiles carry `data-board-item-id`. A tap opens `boardPhotoViewerHtml(option, itemId, view)`:
  - the full-width photo, then title, store, price with its page/search mark, `OPEN_AT` (new tab, `rel="noopener noreferrer"`) and the Keep toggle;
  - left/right swipe moves through that option's photos;
  - close, outside tap or Back (one history entry, the same pattern as `openBoardSheet`'s `pwaOverlay`) returns to the same option;
  - it uses the same image URL (no new fetch).
- Search footer:
  - the iframe is `sandbox="allow-popups allow-popups-to-escape-sandbox"`, never `allow-scripts`;
  - srcdoc = `<base target="_blank">` + the raw HTML;
  - one block under the `SEARCHED_ON_GOOGLE` label, frames sized to content.
- Demo seed: the `board` shot gains two likes, one drop, two keeps and a second round. New seeds feed the two new shots below.
- Shots:
  - `board_search_only`: an option shown from search, with the "Couldn't open the page" note and a "Couldn't find" line visible (hub request chauffeur-board-from-search-shot-1);
  - `board_photo_viewer`: the viewer open on a hero photo.
  - Both are opt-in, at 390x844.

- [ ] **Step 1:** Add tests:
  - `scenario_footer_sandbox_and_base_target`
  - `scenario_photo_viewer_html_and_open_at_link`
  - `scenario_hero_tiles_carry_item_ids`
  - in `test_demo_capture`, the two new shot names declared with labels and readiness.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement, rebuild Tailwind, and capture the three shots (`board`, `board_search_only`, `board_photo_viewer`) to `.work/shots/`.
- [ ] **Step 4:** Gate, in parallel: `test_board_sheet_render`, `test_demo_capture`, `test_board_contract`. Expected: all exit 0.

### Task 8: Merge, served-app run, landing — Claude

- [ ] **Step 1:** Run the independent reviews and fix rounds for both jobs. Commit each job on its branch and merge both into `boards-slice2`. Rerun the merged gate: every file named in Tasks 1 to 7, in parallel.
- [ ] **Step 2: Served app, faked web** (pattern: the task8_e2e harness from slice 1). Each step names the check that proves it:
  1. The outfit mission with two WORK stages ends in one board: one card, one count line.
  2. A kid likes and keeps.
  3. The parent says "show me dress options" in the Argyle chat (the main contact), then the kid says "find other options" in the project thread: each produces a round of full outfits on the same board, the card is rewritten, and a round card is posted.
  4. Allowance spent: the kid's Ask a parent, then the parent's Approve runs one round.
  5. Make my own copy works.
  6. Combine two boards works.
  7. Buy this look puts linked steps in Now.
  8. The photo viewer opens a photo, then Open at the store.
  9. The search chip opens in a new tab.

  Shots for each step at 390 px and admin width: the default sheet, the tray close-up, and the viewer.
- [ ] **Step 3: Cost report.**
  - Requests per tap (1 write plus 0 extra reads).
  - Images per screen; whether the viewer adds fetches (expected 0).
  - Round cost on the real web for one "dress options" round (pro calls, grounded searches, readers, wall-clock, dollars) using the paid key.
- [ ] **Step 4:** Send the owner a side-by-side: their 2026-11-28 screenshots against the new run (one board, honest counts, a dress round of full outfits, the viewer).
- [ ] **Step 5: Land.**
  1. Merge main and run the gate.
  2. Bump with `bump_version.py`.
  3. Add the `system_capabilities.md` entry.
  4. Fast-forward main and push.
  5. Remove the worktrees `slice2-server`, `slice2-ui` and `boards-slice2`.
  6. Send the hub shipped note.
  7. Answer the hub request with `hub_requests.py --answer chauffeur-board-from-search-shot-1 --file <shot> --note ... --by claude`.
  8. Update the `presentation-boards` memory.
