# Boards slice 2 fixes — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the implementers are Codex and Gemini through the Product Hub launcher (see "Who builds what"); they do not commit.

**Goal:** Fix what the owner's second device run found: dress looks dropped silently, two posts per board, wrong counts kept, a boys' shirt for a girl, a slow mission, a tray with no next step, and Find more switched off with an admin link in the PWA.

**Architecture:**
- `services/boards.py`: options carry their own shape. The first-board rule becomes "2+ items in distinct slots". Every failure refuses the present, and the last allowed attempt builds from what passes with a server-written "Left off" line. A new `tray_state` gives the tray its status line and action. `buy` takes a kept set, and `ask_buy` covers children.
- `services/missions.py` gets its own loop: steps run back to back, with a wake event. The push loop stops calling it. Steps record their timing.
- `find_options` takes `who`. The page reader adds a `fit_for` fact, and `build_from_present` refuses clear mismatches from a fixed table.
- `search_state` treats the monthly research cap like the daily one. Off happens only for Missions off or no key. The sheet draws the settings link only on admin.

**Tech Stack:** FastAPI, SQLite JSON doc tables (`storage.boards_table` under `storage.db_lock`), the mission engine (`services/missions.py`, `services/planned.py`), `services/find_options.py` / `find_search.py` / `page_facts.py`, vanilla JS in `static/board_sheet.js` with CSS in `templates/components/board_sheet.html`, node-run JS tests, Playwright demo shots.

**Spec:** `docs/superpowers/specs/2026-11-28-boards-slice-2-fixes.md`. It amends `2026-11-28-boards-slice-2-amendments.md`, `2026-11-28-boards-search-first-design.md` and `2026-11-27-presentation-boards-design.md`, and it wins where they differ. Executors read the fixes spec in full.

## Who builds what (the Claude / Codex / Gemini split)

| Task | Owner | Worktree / branch | Why |
|---|---|---|---|
| 1. Contract v4: tray, purchase items, search reason, copy, fixture | **Claude** | `Chauffeur-boards-fixes` / `boards-fixes` | contract-first seam |
| 2. Option shapes, no silent drops, Left off | Codex (job A) | `../Chauffeur-fixes-server` / `fixes-server`, from Task 1 | server, test-first |
| 3. Tray state, Buy a kept look, Ask a parent to buy, `board_buy` | Codex (job A) | same, continued | server, access |
| 4. One post per board, wider count filter | Codex (job A) | same, continued | engine |
| 5. Who it is for (`who`, `fit_for`, refusal) | Codex (job A) | same, continued | search/reader |
| 6. Monthly cap like daily, default 150, off line | Codex (job A) | same, continued | settings, rounds |
| 7. Missions loop and step timing | Codex (job B) | `../Chauffeur-fixes-loop` / `fixes-loop`, from Task 1 | independent of boards; touches `main.py` and `missions.tick` only |
| 8. Sheet: per-option items, tray, Buy/Ask buttons, admin-only link | Gemini | `../Chauffeur-fixes-ui` / `fixes-ui`, from Task 1 | visual, drives Chromium |
| 9. Five demo shots | Gemini (same conversation) | `fixes-ui` after Claude merges `fixes-server` into it | needs the real `tray_state` |
| 10. Merge, real-web before/after, look checks, side-by-side, land | **Claude** | `boards-fixes` | reviews, browser, landing |

- **Order.**
  - Task 1 goes first.
  - Then three jobs run in parallel: job A (Tasks 2 to 6 in order), job B (Task 7) and Gemini (Task 8).
  - Task 9 starts after job A is reviewed and merged into `fixes-ui`.
  - Before job B lands, Claude takes the "before" timing on `fixes-loop` (Task 10, step 2).
- **Reviews.**
  - Each job gets an independent review (diff file, brief, report).
  - Fix rounds go back to the implementer: Codex `--fresh` with the brief, report and review files (`--resume-last` picks up the reviewer's job in that folder), Gemini `--conversation <id>`.
  - Each fix round ends with a scoped re-review.
- **Reports.** `.work/<job>-report.md` in each worktree, covering what changed and the tests run with output. Include a `## Hub updates` section.
- **Launch** (work id `chauffeur--boards-slice-2-fixes`):

  ```
  hub_note.py --project chauffeur --kind started --title "Boards slice 2 fixes" --likely 1.5d --worst 3d --branch boards-fixes --by claude
  ```

## Global Constraints

- **Tests.**
  - Run from `chauffeur/` as plain scripts with `HA_BASE_URL` unset, using `E:/repositories/Chauffeur/venv/Scripts/python.exe`.
  - Each gate is the explicit list of files its task names, run in parallel. Never select by word match, and never run the whole suite.
  - Style: `from harness import check`, `scenario_*` functions, monkeypatch by assignment restored in `finally`, a TestClient run for every route, a node run for JS.
- **No live network or model in tests.** Use the faked web layer from `tests/test_find_options.py` and a scripted planner.
- **Every board write** goes through `boards.update` with the board `version`. A stale version returns 409 with the `STALE` message and the fresh view, as today.
- **Who may act:**
  - Buy (option or kept look) = parents only, and only on a `commit == 'buy'` board.
  - Ask a parent to buy = a child who can see a `commit == 'buy'` board.
  - A control the viewer cannot use is not drawn, and the server refuses it anyway (403, or 404 when the viewer cannot see the board).
- **Copy** is verbatim from `boards_contract` (Task 1). The server writes every status line, Left off line and refusal; the model never types them.
- **Settings.** The only settings change is the `web_research_cap` default, 40 to 150, in four places: `services/web.py:55` `DEFAULT_MONTHLY_CAP`, `models/schemas.py:1248`, the `settings_registry.py:590` help text "(default 150)", and `templates/config.html:2952` `?? 150`. A stored value is kept.
- **New routes** get a row in `services/access_readers.py`. The new agent tool `board_buy` gets a reader row, a schema, a handler, and its hand path (the tray button).
- **UI.**
  - Data attributes only.
  - No `alert`, `confirm` or `prompt`: use `promptConfirm` and `showGlobalAlert`.
  - Rerun `python tools/build_tailwind.py` after class changes.
- **Compatibility.** A stored v3 board renders as today. That means no `tray` (the server computes it), `purchase` without `items`, and options that fill every slot.
- **Implementers** do not bump `chauffeur/config.yaml` and do not commit.

## Review Focus

1. **A mission step raises, or a runnable mission makes no progress** (paused by its project, or a step that writes nothing). Expected: the missions loop does not spin hot. It logs, waits for the wake event or 30 s, and the push loop is unaffected. Tests: Task 7 `scenario_loop_exception_waits_not_spins` and `scenario_no_progress_mission_does_not_spin`.
2. **A child at the monthly cap taps Ask a parent for more, and a parent approves.** Expected: exactly one round runs, and its finds may pass the monthly cap. A research question outside that round still refuses at the cap. Test: Task 6 `scenario_approved_child_round_runs_past_month_cap`.
3. **On the last allowed attempt, fewer options pass than the minimum.** Expected: no board, and the mission finishes as it does today with every reason in the refusal note. Test: Task 2 `scenario_last_attempt_below_minimum_builds_nothing`.
4. **Count words that are not counts of board things:** "a two-piece set", "top 3 picks", "under 2 weeks", "one of these". Expected: the sentence stays. Test: Task 4 `scenario_counts_ignore_non_counts`.
5. **A parent buys the kept look, then the tray changes and they buy again.** Expected: the same set bought twice writes one checklist. A different complete set writes a second checklist, and `purchase` shows the latest. Test: Task 3 `scenario_buy_kept_same_set_once_new_set_again`.

---

### Task 1: Contract v4 — Claude

**Files:**
- Modify: `chauffeur/services/boards_contract.py`, `chauffeur/services/boards.py` (bridge only: `view` emits `tray` with read-only defaults)
- Create: `chauffeur/tests/fixtures/board_view_v4.json`, `chauffeur/tests/fixtures/make_board_view_v4.py`
- Modify: `chauffeur/tests/test_board_contract.py`

**Interfaces — Produces (in `boards_contract.py`):**
- `VIEW_KEYS_V3 = VIEW_KEYS` (frozen). `VIEW_KEYS = VIEW_KEYS_V3 | {'tray'}`.
- `TRAY_KEYS = {'state', 'line', 'action', 'shape', 'total', 'pieces'}`.
  - `TRAY_STATES = ('none', 'shortlist', 'partial', 'mixed', 'complete', 'blocked')`.
  - `TRAY_ACTIONS = (None, 'find_more', 'buy', 'ask_buy', 'asked_buy')`.
  - `shape` is the slot ids of the closest shape, in board slot order.
  - `total` is None or `{'amount', 'currency', 'source'}`.
  - `pieces` is the number of kept items.
- `SEARCH_KEYS` gains `'reason'`: `'day' | 'month' | None`.
- `PURCHASE_KEYS` gains `'items'`: the bought item ids (the option's items for an option buy). `option_id` is None for a kept look.
- Copy constants:
  - `TRAY_PARTIAL = "Kept {k} of {n} pieces. Find more fills the rest."`
  - `TRAY_MIXED = "These pieces come from different looks. Remove one to finish a look."`
  - `TRAY_COMPLETE = "Your look: {n} pieces, {total}."`
  - `TRAY_COMPLETE_NO_PRICE = "Your look: {n} pieces."`
  - `ASK_BUY = "Ask a parent to buy"`
  - `ASKED_BUY = "Asked a parent"`
  - `ASK_BUY_CARD = "{name} wants to buy this look for {title}"`
  - `BUY_KEPT_LINE = "{name} chose the kept look to buy."`
  - `REMOVE = "Remove"`
  - `SEARCH_LABEL_MONTH = "Find more (over this month's research limit)"`
  - `FIND_MORE_CONFIRM_MONTH = "This month's research allowance is used up. Run one more round?"`
  - `SEARCH_OFF = "Find more is off. A parent can turn it on in Chauffeur's settings."`
  - `LEFT_OFF = "Left off: {n} {noun} ({reasons})."`
  - `FIT_REFUSAL = "Option {option}, slot {slot} ({role}): the page says {fit}; this is for a {who}."`
  - `FIT_LABEL = "For"`
- `LEFT_OFF_REASONS`: an ordered dict from reason key to template. Every `{piece}` is "piece" or "pieces" by `n`.
  - `no_url`: `"no store page for {n} {piece}"`
  - `no_record`: `"{n} {piece} not looked up"`
  - `no_slot`: `"{n} {piece} without a slot"`
  - `wrong_fit`: `"{n} {piece} for someone else"`
  - `one_piece`: `"{n} with one piece"`
  - `same_slot`: `"{n} with two pieces in one slot"`
  - `text`: `"{n} with a price or link in the text"`
- `left_off_line(noun: str, count: int, reasons: dict[str, int]) -> str`:
  - the noun is singularised when `count == 1`;
  - reasons are listed in `LEFT_OFF_REASONS` order, zero counts skipped, joined with `", "`.
- `money_text(total: dict) -> str`: `'$' + number` for USD, else `number + ' ' + currency`. It is prefixed with `ABOUT_WORD + ' '` when `source == 'search'`. Number formatting is as `boards._number`.

**The fixture holds:**
- one options board with mixed shapes:
  - 2 dress looks (Dress, Tights, Shoes);
  - 2 separates looks (Top, Skirt, Tights, Shoes);
  - 5 slots in all;
  - one dress item with fact `{'label': 'For', 'value': "Girls'", 'source': 'page'}`;
- `tray_samples`: a parent and a child view for each of `partial`, `mixed`, `complete` (with a search-sourced price) and `blocked`, plus a child `asked_buy`;
- `search_samples` gains `over_adult` and `over_child` with `reason: 'month'`, and `off` with `SEARCH_OFF`;
- a `purchase` with `option_id: null` and `items`;
- a `left_off_samples` list of `(noun, count, reasons, expected line)` that includes the spec's example: `('looks', 3, {'no_url': 2, 'no_slot': 1}, "Left off: 3 looks (no store page for 2 pieces, 1 piece without a slot).")`.

- [ ] **Step 1:** Add these scenarios to `test_board_contract.py`:
  - `scenario_v4_fixture_matches_keys`
  - `scenario_v4_tray_states_and_actions`: every sample's state is in `TRAY_STATES`, its action is in `TRAY_ACTIONS`, and its line equals the formatted constant.
  - `scenario_left_off_line_examples`
  - `scenario_money_text_about`
  - `scenario_v3_fixture_still_valid`
- [ ] **Step 2:** Run `tests/test_board_contract.py`. Expected: FAIL.
- [ ] **Step 3:** Add the constants and helpers, the bridge, and the fixture. Update the module docstring to cite the fixes spec.
- [ ] **Step 4:** Run the gate in parallel: `test_board_contract`, `test_boards`, `test_board_sheet_render`, `test_board_rounds`. Expected: all exit 0.
- [ ] **Step 5:** Commit on `boards-fixes`.
  - Write the briefs: `.work/server-brief.md` (Tasks 2 to 6), `.work/loop-brief.md` (Task 7), `.work/ui-brief.md` (Task 8).
  - Create the three worktrees from this commit and copy `.codex-tmp/sitecustomize.py` into both Codex worktrees.
  - Send the hub started note and launch the three jobs.

### Task 2: Option shapes, no silent drops, Left off — Codex

**Files:**
- Modify: `chauffeur/services/boards.py` (`build_from_present` L607-744, `round_goal` L166), `chauffeur/services/missions.py` (present branch L1936-1956)
- Test: `chauffeur/tests/test_mission_present.py`, `chauffeur/tests/test_board_rounds.py`, `chauffeur/tests/test_boards.py`

**Interfaces — Produces:**
- `boards.build_from_present(action, mission, board=None, *, last_attempt=False) -> (fields | None, note | None)`.
  - **Option rule:** on a multi-slot options board, first board or round, an option fails when it:
    - has fewer than 2 items (`one_piece`, existing `SINGLE_ITEM_REFUSAL` text in the note);
    - has two items in one slot (`same_slot`);
    - has any failing item: no record (`no_record`), no HTTP(S) page (`no_url`), an invalid slot (`no_slot`) or a fit mismatch (`wrong_fit`, Task 5);
    - has money or a link in its title or note (`text`).
  - **The "fills every slot" check is removed.** Declared slots that no built option uses are left off the board's `slots`.
  - **Not last attempt:** any failing option returns `(None, note)`. The note lists every reason, as the existing per-item messages do (cap 600 chars).
  - **`last_attempt=True`:**
    - Failing options are left off whole. If at least the minimum pass, the board builds and `fields['left_off'] = C.left_off_line(noun, n_failed, reasons)`.
    - If fewer pass, the result is `(None, note)` as today.
    - A summary money mismatch stays fatal.
- `missions.py` present branch:
  - It counts `failed_before` before building and passes `last_attempt=(failed_before >= 2)`.
  - When `fields.get('left_off')`, the line is appended after the summary in the person's message (DM and done card summary), before the count line.
- `round_goal`: the composed goal gains the sentence `"Each option is a complete outfit built from the pieces that go with it; an option does not need every slot on the board."`. It is worded with the board noun's singular in place of "outfit" when the noun is not an outfit noun. Keep the sentence verbatim for `noun in ('outfits', 'looks')`.

- [ ] **Step 1: Write failing tests:**
  - `test_mission_present.py`:
    - `scenario_dress_and_separates_build_one_board_with_union_slots`: 3 dress looks (Dress/Tights/Shoes) and 2 skirt looks (Top/Skirt/Tights/Shoes) give 5 options and 5 slots, and `left_off` is absent.
    - `scenario_bad_option_refuses_with_every_reason`: a 1-item option plus an option with an unknown record give `(None, note)`. The note contains both reasons.
    - `scenario_last_attempt_builds_what_passes_with_left_off`: the same input with `last_attempt=True` builds 3 options and `left_off == "Left off: 2 looks (1 piece not looked up, 1 with one piece)."`.
    - `scenario_last_attempt_below_minimum_builds_nothing` (Review Focus 3).
    - `scenario_third_present_attempt_message_has_left_off_line`: a scripted planner fails twice, then the third present builds. The DM text contains the Left off line before the count line.
    - `scenario_unused_declared_slot_left_off_board`.
  - `test_board_rounds.py`:
    - `scenario_dress_round_with_kept_skirt_builds_dress_looks_without_skirt`
    - `scenario_round_goal_says_option_needs_not_fill_every_slot`
- [ ] **Step 2:** Run those files. Expected: FAIL on the new scenarios.
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run the gate in parallel: `test_mission_present`, `test_board_rounds`, `test_boards`, `test_board_contract`, `test_planned_missions`. Expected: all exit 0.

### Task 3: Tray state, Buy a kept look, Ask a parent to buy, `board_buy` — Codex

**Files:**
- Modify: `chauffeur/services/boards.py` (`view` L1017, `buy` L515; new `tray_state`, `ask_buy`), `chauffeur/main.py` (`_board_write` near L6886; new route beside `/buy` L6928), `chauffeur/services/access_readers.py`, `chauffeur/services/agent_tools_v2.py`, `chauffeur/services/agent_router.py` (tool list beside `board_keep`), `chauffeur/services/voice_tools.py` / `voice_private.py` (only if `board_keep` is listed there; mirror it)
- Create: `chauffeur/tests/test_board_tray.py`
- Modify: `chauffeur/tests/test_board_routes.py`, `chauffeur/tests/test_board_answers.py`

**Interfaces — Produces (in `boards.py`):**
- `shapes(board) -> list[tuple[str, ...]]`: the distinct slot-id tuples of the board's options, in board slot order.
- `tray_state(board, viewer) -> dict` with `TRAY_KEYS`:
  - Boards that are not multi-slot options boards give state `shortlist`, line None, and action `find_more` when `search.state != 'off'`, else None.
  - `K` = the slot ids of `keeps`.
  - Empty `K`: state `none`, action as for shortlist.
  - Closest shape: the most slots shared with `K`; ties go to fewer slots, then to the first in board order.
  - No shape contains `K`: state `mixed`, line `TRAY_MIXED`, action None.
  - `K` equals a shape: state `complete`.
    - Line `TRAY_COMPLETE` with `money_text` of the kept total (same rule as `_total`), or `TRAY_COMPLETE_NO_PRICE`.
    - Action: parent on a buy board = `buy`; child on a buy board = `ask_buy`, or `asked_buy` while their ask is under 24 h old; otherwise None.
  - `K` is a strict subset of a shape:
    - `search.state == 'off'`: state `blocked`, line `search.note`, action None.
    - Otherwise: state `partial`, line `TRAY_PARTIAL` (k = `len(K)`, n = shape length), action `find_more`.
- `view` sets `out['tray'] = tray_state(board, viewer)`, and `purchase.items`.
- `buy(board, viewer, option_id, version, items=None)`:
  - `option_id=None` buys the kept look. `items` must equal the set of `keeps` values, and `tray_state(...).state` must be `complete`; else `ValueError('Keep one piece for every part of a look first.')`.
  - It writes the same checklist steps as an option buy.
  - `purchase = {option_id: None, items, by, at}`, and the thread line uses `BUY_KEPT_LINE`.
  - Repeat guard: `row['purchased_sets']` holds sorted item-id lists. The same set returns the current board unchanged.
- `ask_buy(board, viewer, version) -> dict`:
  - Only for a child on a buy board with a complete tray; else `PermissionError`.
  - It stores `buy_asks[member_id] = time.time()`.
  - It posts to each parent who can see the board, in their Argyle DM, one message with text `ASK_BUY_CARD` and `card = card(board)`. The card has `hero` = the kept items' images (max `MAX_HERO`) and `note = ASK_BUY_CARD`.
  - An ask under 24 h old returns `{'status': 'already'}` and posts nothing. Otherwise it returns `{'status': 'asked', 'board': record}`.
- **Route:** `POST /api/projects/{project_id}/boards/{board_id}/ask-buy` with `{version}`, through `_board_write(..., 'ask_buy')`.
  - `/buy` accepts `{option_id: null, items, version}`.
  - The access_readers rows: `4.1-signed-in`, `projects.can_see`.
- **Agent tool `board_buy`:**
  - Arguments `{board?: str, look: str}`, where `look` is an option title (case-insensitive exact) or `"kept"`. The board is resolved with `boards.for_conversation` like `board_keep`.
  - A parent gets `buy`. A child gets `ask_buy`, whose message is `ASK_BUY_CARD`-based and speakable.
  - It returns `{status, message}` with a person-facing message.

- [ ] **Step 1: Write failing tests in `test_board_tray.py`:**
  - `scenario_tray_partial_line_and_find_more`
  - `scenario_tray_mixed_dress_and_skirt`
  - `scenario_tray_complete_dress_shape_parent_buy_child_ask`
  - `scenario_tray_closest_shape_tie_prefers_fewer_slots`
  - `scenario_tray_blocked_when_search_off`
  - `scenario_tray_shortlist_on_single_slot_board`
  - `scenario_buy_kept_writes_checklist_and_purchase_items`
  - `scenario_buy_kept_same_set_once_new_set_again` (Review Focus 5)
  - `scenario_buy_kept_incomplete_refused`
  - `scenario_child_ask_buy_posts_once_per_24h`: a fake clock; a repeat ask inside 24 h posts nothing; a repeat after 24 h posts again.
  - `scenario_board_buy_tool_parent_buys_child_asks`
- [ ] **Step 2:** Add these scenarios:
  - `test_board_routes.py`:
    - `scenario_child_buy_route_403_and_ask_buy_route_200`
    - `scenario_buy_route_kept_look`
  - `test_board_answers.py`:
    - `scenario_view_has_tray_for_every_viewer`
- [ ] **Step 3:** Run the three files. Expected: FAIL.
- [ ] **Step 4:** Implement the interfaces above.
- [ ] **Step 5:** Run the gate in parallel: `test_board_tray`, `test_board_routes`, `test_board_answers`, `test_board_copy_combine`, `test_boards`, `test_board_contract`, `test_access_register`. For `test_access_register`, only the new rows must be clean; the known baseline failures stay. Expected: all others exit 0.

### Task 4: One post per board, wider count filter — Codex

**Files:**
- Modify: `chauffeur/services/missions.py` (work-stage present L1961-1977), `chauffeur/services/planned.py`, `chauffeur/services/boards.py` (`drop_wrong_counts` L997)
- Test: `chauffeur/tests/test_planned_missions.py`, `chauffeur/tests/test_boards.py`

**Interfaces — Produces:**
- `planned.later_work_pending(mission: dict, stage_id: str) -> bool`: true when any work stage after `stage_id` in `plan['stages']` is in state `pending`, `proposed` or `running`.
- Work-stage present:
  - It DMs the board card only when `later_work_pending(...)` is true.
  - Otherwise it posts nothing. The plan's finish posts the `mission_done` card, whose `boards` list already comes from the present steps (`missions.py:536`).
  - The done card's summary runs through `drop_wrong_counts` (existing L1529), and its count line is attached.
- `drop_wrong_counts(summary, board, allowed=None)`, rewritten to the fixes spec section 5:
  - **Count token:** a number word (one to twenty) or a bare integer.
  - **Not a count:**
    - when preceded by `size`, `sizes`, `$`, `#`, `age`, or a month name (full or three-letter);
    - when followed by `inch`, `inches`, `in`, `cm`, `mm`, `oz`, `%`, `year`, `years`, `am`, `pm`, `ft`, `week`, `weeks`, `day`, `days`;
    - when hyphen-joined to a word (`2-inch`, `two-piece`);
    - when followed by `of` (`one of these`);
    - when preceded by `top` (`top 3`).
  - **Counted nouns:**
    - the board noun and its singular;
    - `options`, `looks`, `sets`, `choices`, `outfits`, `items`, `pieces` and their singulars;
    - every slot role on the board, lowercased, with its plural (`dress`/`dresses`, via a plural helper that mirrors `_singular`).
  - **Matching:** each count binds to the nearest counted noun after it in the same sentence, with no other count in between and any number of words allowed.
  - **Expected value:**
    - `items` and `pieces` = distinct board items;
    - a slot role = the number of options with an item in that slot;
    - everything else = `len(options)` plus `allowed`.

- [ ] **Step 1: Write failing tests:**
  - `test_planned_missions.py`:
    - `scenario_single_work_stage_present_posts_only_done_card`: exactly one DM for the board, the `mission_done` card, carrying the board line and the count line.
    - `scenario_two_work_stages_first_present_posts_board_card_then_done`
  - `test_boards.py`:
    - `scenario_counts_owner_text_one_removed`: the spec's first owner text, verbatim, over a 2-option board.
    - `scenario_counts_owner_text_two_kept`: the second owner text, verbatim.
    - `scenario_counts_found_3_dresses`: kept over 3 dress options, removed over 2.
    - `scenario_counts_ignore_sizes_money_measures_dates`: "size 6 shoes", "$40", "2-inch heels", "December 10".
    - `scenario_counts_ignore_non_counts` (Review Focus 4).
- [ ] **Step 2:** Run both files. Expected: FAIL on the new scenarios.
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run the gate in parallel: `test_planned_missions`, `test_boards`, `test_mission_present`, `test_planned_mission_cards`, `test_mission_chat_cards`. Expected: all exit 0.

### Task 5: Who it is for — Codex

**Files:**
- Modify: `chauffeur/services/find_options.py` (`_validate` L39, `_find_row` L24, `_record` L55), `chauffeur/services/find_search.py` (`search_candidates` L268, prompt L289), `chauffeur/services/page_facts.py` (`structured` L182, `LABELS`), `chauffeur/services/missions.py` (planner prompt L186, L199), `chauffeur/services/boards.py` (`build_from_present` item loop)
- Test: `chauffeur/tests/test_page_facts.py`, `chauffeur/tests/test_find_options.py`, `chauffeur/tests/test_find_search.py`, `chauffeur/tests/test_mission_present.py`

**Interfaces — Produces:**
- `find_options` action: optional `who: str` (1 to 60 chars, no URL or money; else a validation error).
  - It is stored on the find row and on every record as `record['who']`.
  - `search_candidates(what, facts, count, api_key, who=None)` adds the prompt line `FOR: {who}` after `FIND:`.
  - The planner prompt example gains `"who":"girl, 13, girls' size 14"`, plus the sentence `"When the goal names who it is for, pass who."`.
- In `page_facts.py`:
  - `FIT_VALUES = ("Men's", "Women's", "Boys'", "Girls'", "Kids'", "Unisex")`; `LABELS['fit_for'] = C.FIT_LABEL`.
  - `department(text: str) -> str | None`: whole-word, case-insensitive, apostrophe-optional match of `men's|mens`, `women's|womens|ladies`, `boys'|boys`, `girls'|girls`, `kids'|kids|children's|toddler`, `unisex`. It returns the canonical `FIT_VALUES` entry. When several match it returns None, except that `Unisex` wins.
  - `structured` reads `fit_for`:
    - first from `audience`: `suggestedGender` male/female combined with `suggestedMaxAge < 18` gives Boys'/Girls', otherwise Men's/Women's; `audienceType` goes through `department`;
    - then from BreadcrumbList item names and the Product `category` through `department`.
  - `who_class(who: str) -> str | None`: the first whole word that maps.
    - `girl|girls|daughter` = `girl`
    - `boy|boys|son` = `boy`
    - `woman|women|mom|mother|wife` = `woman`
    - `man|men|dad|father|husband` = `man`
    - `child|kid|kids` = `child`
    - `adult` = `adult`
  - `FIT_TABLE`:
    - `girl`: Girls', Women's, Kids', Unisex
    - `boy`: Boys', Men's, Kids', Unisex
    - `woman`: Women's, Unisex
    - `man`: Men's, Unisex
    - `child`: Girls', Boys', Kids', Unisex
    - `adult`: Men's, Women's, Unisex
  - `fits(who, fit_for) -> bool | None`: None when either side is unknown.
- `find_options._record`: on a page read, `fit_for` comes from `structured`. A search-only candidate takes `department(candidate title)`. The value is stored as a fact `{key: 'fit_for', source: 'page'|'search'}` only when known.
- `build_from_present`:
  - An item whose `fits(record['who'], fit_for)` is False fails with `C.FIT_REFUSAL` (reason `wrong_fit`, Task 2 rules).
  - When `fit_for` is known and the item shows at least one other fact, `fit_for` is appended to `show` if under `C.MAX_FACTS`.

- [ ] **Step 1: Write failing tests:**
  - `test_page_facts.py`:
    - `scenario_fit_for_from_audience_gender_and_age`
    - `scenario_fit_for_from_breadcrumb`
    - `scenario_department_unisex_wins_and_ambiguous_none`
    - `scenario_fits_table`
  - `test_find_search.py`:
    - `scenario_prompt_has_for_line_when_who`
  - `test_find_options.py`:
    - `scenario_who_stored_on_records_and_search_only_fit_from_title`
    - `scenario_who_rejects_url_and_money`
  - `test_mission_present.py`:
    - `scenario_mens_page_for_girl_refused_with_fit_note`: the note equals `"Option 2, slot 2 (Shirt): the page says Men's; this is for a girl."`
    - `scenario_unisex_passes_and_unknown_passes_not_shown`
- [ ] **Step 2:** Run the four files. Expected: FAIL on the new scenarios.
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run the gate in parallel: `test_page_facts`, `test_find_search`, `test_find_options`, `test_mission_present`, `test_mission_research_key`, `test_boards`. Expected: all exit 0.

### Task 6: Monthly cap like daily, default 150, off line — Codex

**Files:**
- Modify: `chauffeur/services/boards.py` (`search_state` L141, `start_round` L283), `chauffeur/services/find_search.py` (L282-284), `chauffeur/services/find_options.py` (`run`), the four default sites in Global Constraints
- Test: `chauffeur/tests/test_board_rounds.py`, `chauffeur/tests/test_find_search.py`, `chauffeur/tests/test_settings_registry.py`

**Interfaces — Produces:**
- `search_state(board, viewer)`:
  - **Off only** when Missions are off or there is no Paid Gemini (pro pool) key. Then `note = C.SEARCH_OFF` for every viewer, and `link` = the settings entry anchor for a parent only (as today).
  - The monthly research count at or over the cap behaves as the daily cap does: `over_adult` / `over_child` with `reason = 'month'`. The label is `SEARCH_LABEL_MONTH` for `over_adult`; `over_child` keeps its label.
  - The daily allowance over its cap gives `reason = 'day'`. When both are over, `month` wins. `reason` is None otherwise.
- `start_round(..., over_limit=True)`: an approved or confirmed round launches its mission with `month_over_ok=True` stored on the mission when `reason == 'month'`. A refused unconfirmed round raises `FIND_MORE_CONFIRM_MONTH` for `month`, or the existing `FIND_MORE_CONFIRM` for `day`.
- `search_candidates(..., allow_over_month=False)`: skips the `capped` refusal when true, and still bumps the count. `find_options.run` passes `bool(mission.get('month_over_ok'))`. `web.research` is unchanged and still refuses at the cap.
- The approval path (`board_round` proposal execution) calls `start_round(..., over_limit=True)`, which already covers the month case.

- [ ] **Step 1: Write failing tests:**
  - `test_board_rounds.py`:
    - `scenario_parent_over_month_gets_over_adult_month_label`
    - `scenario_confirmed_round_runs_past_month_cap`: the round's `find_options` succeeds at count >= cap.
    - `scenario_child_over_month_gets_over_child`
    - `scenario_approved_child_round_runs_past_month_cap` (Review Focus 2): one round; a later plain `web.research` still gets `capped`.
    - `scenario_missions_off_is_off_with_note_for_child_and_link_for_parent`
  - `test_find_search.py`:
    - `scenario_default_monthly_cap_150`
  - `test_settings_registry.py`:
    - `scenario_web_research_cap_default_150_everywhere`: schema default, registry text, `web.DEFAULT_MONTHLY_CAP`.
- [ ] **Step 2:** Run the three files. Expected: FAIL on the new scenarios.
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run the gate in parallel: `test_board_rounds`, `test_find_search`, `test_find_options`, `test_settings_registry`, `test_board_answers`, `test_boards`, `test_web_research`. Expected: all exit 0.

### Task 7: Missions loop and step timing — Codex (job B)

**Files:**
- Modify: `chauffeur/services/missions.py` (`step` L1587, `tick` L2141, `launch`, and every place that moves a mission to `running` from another status: answer resume, approval, browse result, retry promotion), `chauffeur/services/find_options.py` (`run`: timing), `chauffeur/main.py` (remove the missions block L749-756 from the push loop; start a missions loop task beside it)
- Create: `chauffeur/tests/test_missions_loop.py`
- Test: `chauffeur/tests/test_missions_engine.py`

**Interfaces — Produces (in `missions.py`):**
- `WAKE = threading.Event()`; `wake() -> None` sets it. Every transition to a runnable status calls `wake()`.
- `run_until_idle(max_steps: int = 200) -> dict`:
  - It repeats the body of `tick()` (reconcile, retry promotion, lost-browse sweep, oldest runnable mission, one step) with no sleep.
  - It stops when nothing is runnable, or when a step leaves the mission's `step_count` and `status` both unchanged (no progress), or at `max_steps`.
  - It returns `{'advanced': n, 'stopped': 'idle'|'no_progress'|'max'}`.
  - `tick()` stays as the one-step entry point for existing tests.
- `async def missions_loop()` in `main.py`, started at app startup beside the push loop:
  - `while True`: run `run_until_idle` in a thread inside try/except, logging `Missions loop error: ...`. Then wait in a thread on `WAKE.wait(30)`, then `WAKE.clear()`.
  - Gates are unchanged: missions enabled, one mission at a time, the step cap and the daily pro-call cap.
- **Step timing:**
  - `step()` takes `time.time()` before and after `_step_once`. Every mission step row added during that call gets `started_at` and `ended_at` (one update by step id).
  - `find_options.run` adds `seconds: {'search': s, 'checks': c}` to its step's `result_json`.

- [ ] **Step 1: Write failing tests in `test_missions_loop.py`:**
  - `scenario_runnable_mission_takes_three_steps_without_sleep`: a scripted planner and a fake clock; `run_until_idle` advances 3 with no `time.sleep` call (patched to raise).
  - `scenario_idle_loop_wakes_on_launch_within_one_second`: the loop is started on a thread with `WAKE.wait` real; `launch` is called; the first step happens within 1 s.
  - `scenario_no_progress_mission_does_not_spin` (Review Focus 1): a paused-by-project running mission stops `no_progress` after 1 attempt.
  - `scenario_loop_exception_waits_not_spins` (Review Focus 1): `run_until_idle` raises; the loop logs and waits on `WAKE` (count the waits).
  - `scenario_step_rows_carry_started_and_ended`
  - `scenario_push_loop_no_longer_calls_missions_tick`: read `main.py`'s push loop body via `inspect.getsource` on the function. This is the one allowed source check, beside the runtime tests above.
- [ ] **Step 2:** Run `tests/test_missions_loop.py`. Expected: FAIL.
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run the gate in parallel: `test_missions_loop`, `test_missions_engine`, `test_planned_missions`, `test_browse_mission`, `test_start_mission`, `test_find_options`. Expected: all exit 0.

### Task 8: Sheet — per-option items, tray, Buy/Ask, admin-only link — Gemini

**Files:**
- Modify: `chauffeur/static/board_sheet.js` (`boardOptionScreenHtml` L698, `boardCompareHtml` L816, `boardTrayHtml` L560, `boardFindMoreHtml` L482, the click handler from L1688), `chauffeur/templates/components/board_sheet.html` (tray CSS L1062-1130), `chauffeur/templates/components/projects_admin.html` (sets `window.CHF_BOARD_ADMIN = true` before the sheet loads), `chauffeur/templates/app.html` (only if the copy table `BOARD_COPY` lives there)
- Test: `chauffeur/tests/test_board_sheet_render.py` (node runs against `board_view_v4.json`)

**Interfaces — Consumes:**
- `view.tray` (Task 1 keys).
- `view.search.reason`.
- Routes:
  - `POST .../buy` with `{option_id: null, items, version}`;
  - `POST .../ask-buy` with `{version}`;
  - both return `{'status': 'success', 'board': view}`, or 409 with `{message, board}`.

**What to build:**
- **Option screen:** draws only the option's own items, with no placeholder for a slot it does not use. The compare table's rows are the slots used by at least one option in view. The cell for an option that does not use the row's slot is blank (not "not found").
- **Tray:**
  - When `tray.line` is set, it shows that status line above the tiles.
  - Beside the line goes the button for `tray.action`:
    - `find_more`: the existing Find more control (its current label and state);
    - `buy`: `BUY_LOOK`, which posts `/buy` with the kept item ids;
    - `ask_buy`: `ASK_BUY`, which posts `/ask-buy`;
    - `asked_buy`: `ASKED_BUY`, disabled;
    - None: no button.
  - `state == 'shortlist'` and `'none'` draw as today.
- **Tiles:**
  - `flex: 0 0 auto`, width 148 px at phone width. The row scrolls sideways with the next tile peeking (no snap that hides the peek).
  - Thumbnail 40 px. The role on line 1 and the title on line 2, each one line with ellipsis.
  - Tapping a tile, but not its ✕, opens `openBoardPhotoViewer(optionId, itemId, tile)` on the option that holds the item. In that viewer, the keep control for a kept item reads `REMOVE`. The ✕ stays.
- **Find more:** with `search.reason === 'month'`, the over-limit confirm uses `FIND_MORE_CONFIRM_MONTH` through `promptConfirm`.
- **Off line:** the `search.note` text always shows. It is wrapped in the `search.link` anchor only when `window.CHF_BOARD_ADMIN === true`. The PWA and wall panel never draw a link.

- [ ] **Step 1: Add node-run scenarios to `test_board_sheet_render.py`:**
  - `scenario_mixed_shapes_option_draws_own_items_only`
  - `scenario_compare_rows_only_used_slots_blank_cell`
  - `scenario_tray_line_and_button_per_state_parent_and_child` (every `tray_samples` entry)
  - `scenario_tray_tile_fixed_width_and_row_scrolls_at_390`: a Chromium run at 390 px; the tile width is 148 px with 4 tiles, and the row's `scrollWidth > clientWidth`.
  - `scenario_tile_tap_opens_viewer_with_remove`
  - `scenario_search_link_only_on_admin`: `CHF_BOARD_ADMIN` unset gives no `<a>`, set gives the `<a>`.
  - `scenario_month_confirm_copy`
- [ ] **Step 2:** Run the file. Expected: FAIL on the new scenarios.
- [ ] **Step 3:** Implement, then rerun `python tools/build_tailwind.py`.
- [ ] **Step 4:** Run the gate in parallel: `test_board_sheet_render`, `test_board_contract`, `test_board_pages`, `test_mission_chat_card_render`. Expected: all exit 0. Save shots at 390 px and 1280 px for each tray state to `.work/shots/`.

### Task 9: Five demo shots — Gemini (after `fixes-server` merges into `fixes-ui`)

**Files:**
- Modify: `chauffeur/tools/demo_seed.py` (`seed_board` and new seeders), `chauffeur/tools/demo_capture.py`
- Test: `chauffeur/tests/test_demo_capture.py`

- [ ] **Step 1:** Seed through the real functions (`boards.keep`, `build_from_present`, `app_state` month count at the cap), never stored fields. Add these shots, each at phone width with the sheet open:
  - `board_mixed_shapes`: dress and separates looks on one board, on a separates option.
  - `board_tray_partial`
  - `board_tray_complete` (parent, Buy this look)
  - `board_tray_complete_child` (Ask a parent to buy)
  - `board_search_over_month`: parent, label `SEARCH_LABEL_MONTH`.
- [ ] **Step 2:** Run `tests/test_demo_capture.py`. Expected: it lists the five new shots OK, and the existing shots stay OK.

### Task 10: Merge, real-web before/after, look checks, land — Claude

- [ ] **Step 1:** Review each job's report against its diff, using an independent reviewer. Run fix rounds and scoped re-reviews. Merge `fixes-server`, then `fixes-loop`, then `fixes-ui` into `boards-fixes`. Rebuild Tailwind and run Task 9.
- [ ] **Step 2: Before timing.**
  - Run in the `fixes-loop` worktree, with job B's timing in place but the old cadence. The harness calls `missions.tick()` and then sleeps 30 s, which is the push loop minus its other work; say so in the report.
  - Use the served app, the real web and the paid key, and the outfit goal (the owner's text).
  - Record: time to the board; per step `ended_at - started_at`, split into model call, search, page checks and wait (the gap to the next `started_at`); pro calls; grounded searches; reader calls; cost.
- [ ] **Step 3: After timing.** Run the same goal on merged `boards-fixes` with the new loop, and record the same numbers. Check in that run:
  - one post per board;
  - the dress looks and the separates looks on one board;
  - the count text honest;
  - no boys' or men's item for the girl (spec 10: if one appears, trace it before landing);
  - the tray flow: keep a full dress look; Buy this look as a parent; Ask a parent to buy as a child.
- [ ] **Step 4: Look checks.**
  - At 390 px and on admin: the default sheet, the tray in each state, the viewer from a tile, and the off line with no link in the PWA and the link on admin.
  - Report the cost: requests per tap and image fetches.
- [ ] **Step 5:** Send the owner a side-by-side (the 2026-11-28 night screenshots against the new board and tray) and the before/after timing table.
- [ ] **Step 6: Land.**
  - Merge main and run the union of the task gates.
  - Run `python chauffeur/tools/bump_version.py`.
  - Add the `system_capabilities.md` entry at the top and commit.
  - In the main folder, `git merge --ff-only boards-fixes`, then `git push`.
  - Remove the worktrees `fixes-server`, `fixes-loop`, `fixes-ui` and `boards-fixes`, and delete their branches.
  - Send the hub shipped note (`--item boards-slice-2-fixes`) and update the memory.
