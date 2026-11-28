# Presentation boards, search first: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the implementers are Codex and Gemini through the Product Hub launcher (see "Who builds what"); they do not commit.

**Goal:** Argyle finds options by grounded search, the server checks each option's page without planner steps, and every option reaches the board with each fact tagged page or search and an honest "Couldn't find" line.

**Architecture:**
- A new planner action `find_options` calls `services/find_options.run`. That function:
  - runs one grounded search through `services/find_search.py`, which attaches each candidate line to a cited URL;
  - checks every candidate page in parallel through `services/page_facts.py` (schema.org readers, then a quote-checked cheap-model reader);
  - stores one lookup record per candidate, with sourced facts.
- `present` names records and fact keys. `services/boards.py` fills the values and keeps search-only items.
- The phone and admin pages render the new item fields from the v2 view through the existing sheet and card builders.

**Tech Stack:** FastAPI, SQLite JSON doc tables (`services/storage_sqlite.py`), requests, Playwright Chromium (existing `browse.render_page`), `concurrent.futures`, the model pools (`services/model_pools.py`), Alpine and vanilla JS, precompiled Tailwind, node-run JS tests.

**Spec:** `docs/superpowers/specs/2026-11-28-boards-search-first-design.md`. It extends `docs/superpowers/specs/2026-11-27-presentation-boards-design.md`. Read the whole search-first spec, plus sections 5, 6 and 7.5 of the boards spec.

## Who builds what (the Claude / Codex / Gemini split)

| Task | Owner | Worktree / branch | Why this owner |
|---|---|---|---|
| 0. Spike: grounded attach rate on the three goals; save fixtures | **Claude** | `Chauffeur-search-first` / `search-first` | real paid-key calls, decision gate |
| 1. Contract v2: view fields, fixture, contract tests | **Claude** | same | contract-first seam between the two implementers |
| 2. Page readers and the any-page look-up | Codex | `../Chauffeur-find-server` / `find-server`, from `search-first` after Task 1 | server, test-first |
| 3. Search adapters and the link rule | Codex | same, continued | parsing against recorded fixtures |
| 4. `find_options`: orchestration, records, engine action, settings | Codex | same, continued | engine integration |
| 5. `present` revised; view, totals, spoken | Codex | same, continued | provenance and validation |
| 6. Sheet and card: source tags, missing line, open-page note, footer, demo seed | Gemini | `../Chauffeur-find-ui` / `find-ui`, from `search-first` after Task 1 | visual work, drives Chromium |
| 7. Merge, real-web runs, cost report, side-by-side, landing | **Claude** | `search-first` | reviews, browser checks, landing |

- **Order and gates.**
  - Task 0 gates everything. If its decision rule picks the two-pass extraction (spec section 10), Claude edits Task 3's Step 3 before launching; the interfaces do not change.
  - Tasks 2 to 5 (one Codex job, run in order) and Task 6 (Gemini) run in parallel against the Task 1 fixture.
- **Reviews.**
  - Each task gets an independent review from a diff file, the brief and the report.
  - Fix rounds go back to the same implementer: `--resume-last` for Codex, `--conversation <id>` for Gemini.
  - Each fix round ends with a scoped re-review.
- **Reports.** Implementers write `docs/superpowers/reports/<task>.md` with what changed, the tests run with their output, and a `## Hub updates` section.
- **Landing.** One landing after Tasks 2 to 6 merge into `search-first`. The v2 view fields without the UI would hide the source tags and the missing line, which is the point of the change.
- **When work starts:**

  ```
  hub_note.py --project chauffeur --kind started --title "Boards search first" --likely 2d --worst 4d --branch search-first --by claude
  ```

## Global Constraints

- **Tests.**
  - Run from `chauffeur/` as plain scripts with `HA_BASE_URL` unset (`env -u HA_BASE_URL E:/repositories/Chauffeur/venv/Scripts/python.exe tests/test_x.py`).
  - Gates are the explicit files each task names. Run them in parallel. Never select by word match, and never run the whole suite.
  - Test style: `from harness import check`, `scenario_*` functions, monkeypatch by assignment restored in `finally`.
- **No live network in tests.**
  - Search goes through recorded fixtures under `tests/fixtures/find/`.
  - Pages come from saved HTML under `tests/fixtures/pages/`.
  - The cheap model is a stub function passed in.
- **Links.** A candidate's link is a cited URL or a fetched page's final URL, never a URL the model typed that matches no citation (spec 4.2).
- **Images** come only from a fetched page (`image_url`). Facts are never typed by the planner (spec 4.5).
- **Copy, verbatim:**
  - `"from search"`
  - `"Couldn't find: "` + keys joined by `", "` + `"."`
  - `"Couldn't open the page ("` + note without its final period + `"). Shown from search."`
  - `"Not checked in time."`
  - `"The page did not show this item."`
  - `"This mission has used its page checks."`
  - `"about $118"`
  - card line `"3 looks · from about $118"` (the `·` is U+00B7)
- **Fact values** are at most 40 characters. An item shows at most 4 facts (`boards_contract.MAX_FACTS`). `find_options` takes 1 to 6 facts and a `count` of 3 to 8 (default 6).
- **Bounds:** 4 plain fetches at once; Chromium one at a time, at most 3 renders per find; the search call times out at 120 s; `find_check_seconds` default 90, counted from the end of the search; `mission_cap_finds` default 6; page checks count against `mission_cap_lookups` (30).
- **Settings** go in `services/settings_registry.py` and `models/schemas.py`, never `config.html`.
- **UI.** New UI uses data attributes only; no `onclick` with interpolated ids. No `alert`, `confirm` or `prompt`. After template class changes, run `python tools/build_tailwind.py`.
- **Slice-1 compatibility.** A stored slice-1 board (facts without `source`, items without `checked`) renders exactly as before.
- **Implementers** do not bump `chauffeur/config.yaml` and do not commit.

## Review Focus

1. **The grounded answer is formatted** (numbered list, markdown bullets, `**bold**` titles, a markdown link `[Target](https://...)`). Expected: lines still parse; the markdown URL counts as a named URL only if it matches a citation. Test: Task 3 `scenario_parses_markdown_shaped_lines`.
2. **A citation is still Google's redirect link because the resolve failed.** Expected: the candidate keeps the redirect URL as its link. The page check follows it through the guarded fetch, and the record's `final_url` (the real page) becomes the shown link once read. Test: Task 4 `scenario_unresolved_redirect_link_becomes_final_url`.
3. **The same page is cited twice in one answer, or by two finds in one mission.** Expected: within a find, one candidate per normalised URL and title (a page listing three camp sessions gives three candidates, an identical line twice gives one). Across finds the records stay separate, but the page is fetched once per mission (reused within 24 hours). Tests: Task 3 `scenario_dedupes_same_url_and_title`; Task 4 `scenario_second_find_reuses_page_check`.
4. **Prices written differently on the page and in the value** ("$1,299.00" vs "1299", "1.299,00 €"). Expected: the number check compares digit runs with separators removed, so a true quote passes and a quote without the number fails. Test: Task 2 `scenario_quote_number_check_ignores_separators`.
5. **The person steers or stops the mission while a find is running (up to 90 s).** Expected: the find's step is not added when `planned.work_is_current` fails or the mission was stopped. A steer note is read on the next turn, and no board is built from a stale find. Test: Task 4 `scenario_stop_during_find_adds_no_step`.

---

### Task 0: Spike — Claude

**Files:**
- Create: scratchpad `spike_find.py` (not committed)
- Create: `chauffeur/tests/fixtures/find/gemini_heels.json`, `gemini_camp.json`, `gemini_plumber.json` (raw `generateContent` responses, API key stripped, home town replaced by `Springfield`)
- Create: `docs/superpowers/reports/search-first-spike.md`

**Done 2026-11-28.** Verdict: proceed single-pass with a revised link rule (Tasks 2 to 4 updated). Report: `docs/superpowers/reports/search-first-spike.md`.

- [x] **Step 1:** Write the spike script. For each goal in spec 5.1 (heels), 5.2 and 5.3:
  - make one grounded call with `_gemini_grounded`'s payload, using the candidate-line prompt from Task 3 Step 3 and the paid key (`model_pools.api_key_for_pool('pro')`);
  - save the raw response;
  - resolve the chunk URLs;
  - run the existing `page_lookup.fetch` and `browse.render_page` on each attached URL.
- [x] **Step 2:** Run it and record these measures in the report, per goal:
  - lines;
  - lines attached to exactly one citation;
  - attached URLs that are product or listing pages versus category pages (judged by hand and noted);
  - search facts per attached line;
  - pages read (plain, Chromium, wall);
  - wall-clock time and token counts.
- [x] **Step 3:** Apply the spec 10 decision rule and write the verdict in the report: "proceed", or "two-pass". If the verdict is two-pass, edit Task 3 Step 3 here before any brief is written. If category pages dominate, add a hub `needs-you` note with the numbers and stop (Brave and SerpApi are not options for v1, owner ruling 2026-11-28).
- [x] **Step 4:** Commit the fixtures and the report on `search-first`.

### Task 1: Contract v2 — Claude

**Files:**
- Modify: `chauffeur/services/boards_contract.py`
- Create: `chauffeur/tests/fixtures/board_view_v2.json`, `chauffeur/tests/fixtures/make_board_view_v2.py`
- Modify: `chauffeur/tests/test_board_contract.py`

**Interfaces:**
- **Produces (constants in `boards_contract.py`, with the docstring updated):**
  - `FACT_KEYS = {'label','value','source'}`, where `source` is `'page' | 'search' | None` (None = slice-1 board).
  - `ITEM_KEYS` gains `'checked'` (`'page' | 'search' | None`), `'missing'` (list of display labels, possibly empty) and `'check_note'` (str or None).
  - `MONEY_KEYS = {'amount','currency','source'}`. An item price's `source` is `'page' | 'search' | None`. An option `total.source` is `'search'` when any part is search, else `'page'`.
  - `VIEW_KEYS` gains `'search_footers'`: a list of Google Search Suggestions HTML strings, one per round that has one, possibly empty.
  - `FACT_SOURCES = ('page','search')`, `CHECKED = ('page','search')`.
  - `ABOUT_WORD = 'about'`, `FROM_SEARCH = 'from search'`, `MISSING_PREFIX = "Couldn't find: "`.
  - Docstring rule for `summary_line`: "from about {price}" when the minimum comes from a total or price whose `source` is `'search'`.
- **Fixture v2** holds at least:
  - a multi-slot board with one fully page-checked item;
  - one search-only item (`checked: 'search'`, `check_note: 'That store blocks automated readers.'`, no image, price `source: 'search'`, `missing: ['Shipping']`);
  - an option whose total has `source: 'search'`;
  - a compare board with a missing cell;
  - one `search_footers` entry;
  - hostile strings (`'`, `<script>`, `"`) in a fact value and in `check_note`.
- **The v1 fixture stays** as the slice-1 compatibility sample.

- [ ] **Step 1:** Add `scenario_v2_fixture_matches_keys`, `scenario_v2_sources_are_enumerated` and `scenario_v1_fixture_still_valid` to `test_board_contract.py`. Each asserts the key sets and enum values above against the fixture JSON.
- [ ] **Step 2:** Run `tests/test_board_contract.py`. It should fail on the missing constants or fixture.
- [ ] **Step 3:** Update the constants and generate the fixture with `make_board_view_v2.py`.
- [ ] **Step 4:** Run `tests/test_board_contract.py`. All scenarios pass.
- [ ] **Step 5:** Commit. Then write the two briefs (`.work/server-brief.md` covering Tasks 2 to 5, `.work/ui-brief.md` covering Task 6), create both worktrees from this commit, and launch both through the hub launcher.

### Task 2: Page readers and the any-page look-up — Codex

**Files:**
- Create: `chauffeur/services/page_facts.py`
- Modify: `chauffeur/services/page_lookup.py` (extract `read_page`; `look_up_page` reads any page and stores sourced facts)
- Create: `chauffeur/tests/test_page_facts.py`, saved pages under `chauffeur/tests/fixtures/pages/` (`product_variants.html`, `event_course.html`, `plumber.html`, `hotel.html`, `recipe.html`, `camp_noschema.html`)
- Modify: `chauffeur/tests/test_page_lookup.py`

**Interfaces:**
- **Produces in `page_facts.py`:**
  - `LABELS: dict[str, str]`: key to display label for every key in spec 4.3's table (`price` "Price", `availability` "In stock", `sizes` "Sizes", `colors` "Colors", `shipping` "Ships", `rating` "Rating", `brand` "Brand", `dates` "Dates", `times` "Times", `location` "Where", `ages` "Ages", `phone` "Phone", `address` "Address", `hours` "Hours", `area` "Serves", `checkin` "Check-in", `amenities` "Amenities", `time` "Time", `serves` "Serves", `diet` "Diet").
  - `SYNONYMS: dict[str, str]`: at least cost/price, delivery/shipping, shipping time/shipping, sizes available/sizes, age range/ages, telephone/phone, opening hours/hours.
  - `normalize(names: list[str]) -> list[dict]`: each entry is `{key, label, known: bool}`. An unknown name gets key = lowercase slug (`[a-z0-9_]`, at most 24 characters) and label = the name trimmed to 24 characters.
  - `structured(html: str, base_url: str) -> dict[str, str]`: key to value of at most 40 characters, from JSON-LD types per spec 4.3. Sizes and colors are joined ranges or lists ("6 to 11", "Black, Navy"). A price is a number string; the currency goes to `structured_price`.
  - `structured_price(html, base_url) -> tuple[float|None, str|None]`.
  - `shows_item(title: str, page_title: str, text: str) -> bool`: True when at least half of `title`'s words of 4 or more letters, minus the stop list `{with, women, womens, black, shoes, shoe, that, this, from, your}`, appear in `page_title` plus the whole `text`. A title with no such words returns True. Spike calibration: real item pages score 1.0, the DSW app shell 0.0, the Walmart wall 0.0.
  - `quote_ok(quote: str, value: str, text: str) -> bool`: whitespace- and case-normalised containment, plus the digit-run check with `,` `.` and spaces removed inside numbers.
  - `generic(text: str, wanted: list[dict], call) -> dict[str, dict]`: `call(system, prompt) -> dict` is the cheap-model function. Returns `{key: {value, quote}}` for the facts passing `quote_ok`.
  - `GENERIC_SYSTEM` (the prompt; page text is data, answer only from it, JSON `{key: {value, quote}}`).
- **Produces in `page_lookup.py`:**
  - `read_page(url: str, *, chromium: bool = True) -> tuple[str, str]` returns `(final_url, html)`. It holds today's fetch and wall logic and accepts pages with no product data. Chromium runs on a refusal status, a wall, or plain text under 1,000 characters with no JSON-LD of a spec 4.3 type; it no longer runs on "no product data" alone. It raises `ValueError(note)` with today's notes.
  - Walls: add `'robot or human'` to `CHALLENGE_TITLES` and `'blocked'` to the wall path segments. Walmart serves this page at `/blocked?url=<base64>`; the spike found it stored as a product title by today's `look_up_page`.
  - `look_up_page(url, mission_id, facts: list[str] | None = None)` stores the spec 4.4 record (`origin 'page'`, `facts`, `requested`, `missing`, `checked 'page'`, `price_source`).

- [ ] **Step 1: Write failing tests in `test_page_facts.py`:**
  - `scenario_product_variants_sizes_shipping`: `structured` on `product_variants.html` gives `price`, `sizes == '6 to 11'`, and `shipping` containing `'2'` and `'4'` from `shippingDetails`.
  - `scenario_event_course_dates_ages`: `dates`, `ages`, `location`.
  - `scenario_plumber_phone_hours_area`: `phone`, `hours`, `area`, `rating`.
  - `scenario_hotel_and_recipe_readers`.
  - `scenario_generic_keeps_quoted_fact_and_drops_unquoted`: the stub returns one fact whose quote is in `camp_noschema.html` text and one whose quote is not. Only the first survives.
  - `scenario_quote_number_check_ignores_separators`: `quote_ok('Price: $1,299.00', '1299', text)` is true; `quote_ok('Price: $1,199.00', '1299', text)` is false.
  - `scenario_normalize_synonyms_and_free_names`: `normalize(['cost','shipping time','license'])` gives keys `price`, `shipping`, `license` with `known` True, True, False.
- [ ] **Step 2: Add to `test_page_lookup.py`:**
  - `scenario_non_product_page_is_readable`: a camp page with no product data is stored, not refused with "That page shows no product."
  - `scenario_lookup_record_has_sources`: the record holds `origin 'page'`, `checked 'page'` and facts with `source 'page'`.
  - `scenario_walmart_robot_page_is_a_wall`: a saved page titled "Robot or human?" at `https://www.walmart.com/blocked?url=L2lwL3g=` is refused with the blocked note by `look_up_page`.
  - `scenario_chromium_not_used_for_text_rich_page`: a 3,000-character plain page with no JSON-LD returns without a render (the render stub fails the test if called).
  - In `test_page_facts.py`: `scenario_shows_item_calibration` (real title 1.0 passes; a site-wide shell title with 56 characters of text fails; a session deep in a long page passes).
  - Keep every existing scenario green, including the wall and private-address ones.
- [ ] **Step 3:** Run both files and confirm the new scenarios fail.
- [ ] **Step 4:** Implement `page_facts.py` and the `page_lookup.py` changes.
- [ ] **Step 5:** Gate, in parallel: `tests/test_page_facts.py`, `tests/test_page_lookup.py`, `tests/test_board_routes.py`. All pass.

### Task 3: Search adapters and the link rule — Codex

**Files:**
- Create: `chauffeur/services/find_search.py`
- Create: `chauffeur/tests/test_find_search.py`; fixtures `tests/fixtures/find/anthropic_sample.json`, `openai_sample.json`, built from each API's documented response shape
- Use (committed by Task 0): `tests/fixtures/find/gemini_heels.json`, `gemini_heels_one_store.json`, `gemini_camp.json`, `gemini_plumber.json`, each with a `<name>.resolved.json` map from grounding redirect to first-hop URL (tests patch `resolve_first_hop` with it)

**Interfaces:**
- **Consumes:** `web._resolve_url`, `web._month_count`, `web.budget_guard`, the `web_research_via` / `web_research_enabled` / `web_research_cap` settings, and `page_facts.normalize`.
- **Produces:**
  - `CANDIDATE_SYSTEM`: the search prompt. The spike's text, verbatim:

    ```
    Use Google Search to find specific options a household can choose among. Each option must be one specific thing with its own page: a product page, a business's own site or listing, a session or event page. Never a category page, a search results page, or a list article. Spread the options across different stores or providers where the web allows.
    Write one option per line, in exactly this format and nothing else:
    Title | Store or provider | Label: value; Label: value
    Use only the labels you are given, with short values copied from the page or search result. Leave a label out when you could not find it. Plain text only: no intro, no numbering, no markdown, no JSON.
    ```

    The user part is `FIND: <what>\nLABELS: <labels joined by ", ">\nHOW MANY: <count>`. For the Claude and OpenAI routes, "Google Search" reads "web search". The Gemini call keeps the model's default thinking level (no `thinkingConfig`) and times out at 120 seconds.
  - `resolve_first_hop(url: str) -> str`: for a grounding redirect, a `HEAD` with redirects off, returning the `Location` header; any other URL, or a failure, returns the input unchanged. It never follows the destination's own redirects (`web._resolve_url` does, and Walmart turns that into its wall URL).
  - `parse_lines(text: str) -> list[dict]`: each entry is `{start, end, title, store, named_url, pairs: {key: value}}`. Tolerates numbering, bullets, `**` and markdown links.
  - `norm_url(url: str) -> str`: lowercase host, no `www.`, no trailing slash, `utm_*`, `gclid` and `fbclid` stripped.
  - `attach(lines, spans: list[dict], allowed_urls: set[str]) -> tuple[list[dict], int]`. A span is `{start, end, url}` with resolved URLs. Rule per spec 4.2 (revised by the spike):
    - a named URL wins when `norm_url` matches an allowed one;
    - otherwise group the overlapping spans' URLs by host (lowercase, no `www.`), keeping first-seen order;
    - one host: use it. Several: the host whose second-level label (alphanumerics, at least 4 characters) appears in the line's store or title, when exactly one does. Else the host with strictly the most URLs. Else drop;
    - within the host, the URL whose path (URL-decoded) shares the most words of 3 or more letters with the title; ties go to first seen;
    - dedupe by `(norm_url, casefolded title)`.

    Returns `(candidates, dropped)`; each candidate is `{title, store, url, facts: [{key, label, value, source: 'search', url}]}`.
  - Span builders: `gemini_spans(data) -> (text, spans, urls, queries, suggestions_html)`, `anthropic_spans(data)` and `openai_spans(data)`, each with the same return shape. Spans are in character offsets of `text`. Gemini's `segment.startIndex/endIndex` are UTF-8 byte offsets and must be converted.
  - `search_candidates(what: str, facts: list[dict], count: int, api_key: str | None) -> dict` returns `{status: 'ok', candidates, dropped, queries, provider, suggestions_html}` or `{status: 'disabled'|'capped'|'no_key'|'unsupported'|'error', message}`. `unsupported` when `web_research_via` is not `model` or the provider is Ollama; its message names the setting. It counts 1 against `web_research_cap`. It never calls Brave or SerpApi.

- [ ] **Step 1: Write failing tests on the Task 0 fixtures and the documented samples:**
  - `scenario_gemini_supported_line_attaches`;
  - `scenario_unsupported_line_dropped_and_counted`;
  - `scenario_typed_url_without_citation_ignored`;
  - `scenario_two_url_support_without_named_url_dropped`;
  - `scenario_parses_markdown_shaped_lines`;
  - `scenario_dedupes_same_url_and_title`;
  - `scenario_spike_fixture_attach_counts`: under the revised rule, `gemini_heels` attaches 5 of 6 (the SHEIN line ties across 3 hosts and drops), `gemini_heels_one_store` 6 of 6 (all Walmart `/ip/` pages, one by plurality), `gemini_camp` 6 of 6 (6 candidates on 2 pages), `gemini_plumber` 6 of 6 (Mike Williams by store-host match over a directory; two by plurality);
  - `scenario_same_site_support_picks_title_path` (a Walmart line supported by a `/browse/` page and an `/ip/<title words>` page attaches to the `/ip/` page);
  - `scenario_byte_offsets_with_non_ascii` (a line after an en dash still attaches to its own support);
  - `scenario_first_hop_resolve_never_follows_store_redirect` (a stub where the redirect points to `/ip/x` and `/ip/x` points to `/blocked` returns `/ip/x`);
  - `scenario_anthropic_and_openai_spans`;
  - `scenario_non_model_route_unsupported` (`web_research_via` `brave` or `serpapi`, or provider Ollama, gives `unsupported` and makes no network call);
  - `scenario_disabled_and_capped_statuses`.
- [ ] **Step 2:** Run `tests/test_find_search.py` and confirm it fails.
- [ ] **Step 3:** Implement `find_search.py` (single grounded pass, unless Task 0 rewrote this step).
- [ ] **Step 4:** Gate, in parallel: `tests/test_find_search.py`, `tests/test_web_research.py`, `tests/test_mission_research_key.py`. All pass.

### Task 4: `find_options` — Codex

**Files:**
- Create: `chauffeur/services/find_options.py`
- Modify: `chauffeur/services/storage.py` and `chauffeur/services/storage_sqlite.py` (`finds_table`)
- Modify: `chauffeur/services/missions.py`: the action line in `_system_prompt` (`:174-195`), the prompt rule from spec 4.1, the LOOKUPS block (`:308-318`), and the action handler beside `look_up` (`:1770`)
- Modify: `chauffeur/services/boards.py` (`delete_for_project` also removes finds)
- Modify: `chauffeur/services/settings_registry.py`, `chauffeur/models/schemas.py` (`mission_cap_finds` 6, `find_check_seconds` 90)
- Create: `chauffeur/tests/test_find_options.py`

**Interfaces:**
- **Consumes:** `find_search.search_candidates`, `page_lookup.read_page`, `page_facts.structured`, `page_facts.structured_price`, `page_facts.generic`, `page_facts.normalize`.
- **Produces:**
  - `find_options.run(mission: dict, action: dict, *, call=None) -> dict`. Validates `what` (1 to 200 characters), `facts` (1 to 6) and `count` (3 to 8). Enforces `mission_cap_finds`. Checks pages with a `ThreadPoolExecutor(4)`, Chromium serialised by a module lock with at most 3 renders. Stops at `find_check_seconds`. Merges facts per spec 4.3 and stores the records and one `find` row. Returns `{status: 'ok', find, records: [compact], dropped, queries}` or `{status, note}`.
  - The default `call` for the generic reader is one `flash`-tier model call on the paid key (`model_pools.api_key_for_pool('pro')`, else the free key), with a 30-second timeout and no retry.
  - `find_options.compact(record) -> dict` returns `{record, title, store, checked, facts: [{key, value, source}], missing, check_note}`.
  - Page reuse: a page fetched by this mission within 24 hours (same `norm_url`) is not fetched again; its facts are reused.
  - After `read_page`, `page_facts.shows_item(candidate title, page title, page text)` must hold. Otherwise the candidate stays search-only with `check_note` `"The page did not show this item."`.
  - Bounds: the search call times out at 120 s; `find_check_seconds` starts when the search returns.
  - Planner action `{"action":"find_options","what":...,"facts":[...],"count":6}`. Its step is `{'kind':'tool','name':'find_options'}`, and `result_json` is shown whole in the transcript, like `look_up`. The LOOKUPS block shows `id | title | store | checked | facts key=value(source) | missing`.

- [ ] **Step 1: Write failing tests (real registry, faked search and pages):**
  - `scenario_find_then_present_end_to_end`: three candidates (one readable, one walled, one sleeping past a 1-second `find_check_seconds`), then `present`, then a board with 3 items. The walled item has `checked 'search'` with its note, the slow one has `"Not checked in time."`, the missing labels are right, and exactly one planner step ran before `present`.
  - `scenario_cap_finds_and_lookups`: the 7th find is refused. Past `mission_cap_lookups`, candidates come back search-only with `"This mission has used its page checks."`
  - `scenario_unresolved_redirect_link_becomes_final_url`.
  - `scenario_second_find_reuses_page_check`.
  - `scenario_page_without_item_stays_search` (a readable page whose title and text do not name the candidate gives `checked 'search'` and `"The page did not show this item."`).
  - `scenario_stop_during_find_adds_no_step`.
  - `scenario_project_delete_removes_finds`.
  - `scenario_prompt_names_find_options`.
- [ ] **Step 2:** Run `tests/test_find_options.py` and confirm it fails.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Gate, in parallel: `tests/test_find_options.py`, `tests/test_mission_present.py`, `tests/test_planned_missions.py`, `tests/test_settings_registry.py`, `tests/test_page_lookup.py`. All pass.

### Task 5: `present` revised; view, totals, spoken — Codex

**Files:**
- Modify: `chauffeur/services/boards.py` (`build_from_present`, `_total`, `_prices`, `summary_line`, `spoken`, `view`, `card`)
- Modify: `chauffeur/services/missions.py` (the `present` action line: `record` and `show`; the finish DM count line from spec 4.7)
- Modify: `chauffeur/tests/test_boards.py`, `chauffeur/tests/test_mission_present.py`

**Interfaces:**
- **Consumes:** the v2 constants from Task 1, and records from Tasks 2 and 4.
- **Produces:**
  - `boards.view` emits the v2 keys exactly as `board_view_v2.json`.
  - `item.facts` comes from `show` keys against the record, with `source` set. `missing` holds the labels of the record's `missing` keys.
  - Price `source` comes from `price_source`.
  - `search_footers` comes from the finds of the board's round missions.
  - Slice-1 items get `source: None`, `checked: None`, `missing: []` and `check_note: None`.
  - `boards.counts(board) -> tuple[int, int]` returns (items checked on a page, items from search only), used by `spoken` and the finish DM.

- [ ] **Step 1: Write failing tests:**
  - `scenario_present_show_keys_fill_values`;
  - `scenario_label_value_facts_refused` (the note names `show`);
  - `scenario_note_with_money_or_url_refused` (`"$49"`, `"49 dollars"`, `"https://x.com"`);
  - `scenario_summary_amount_must_be_a_board_total` ("from about $118" passes when 118 is a computed total; "$99" that matches no total is refused);
  - `scenario_search_only_item_kept`;
  - `scenario_invented_record_dropped`;
  - `scenario_lookup_alias_accepted`;
  - `scenario_total_about_when_any_search_price` (summary line `"3 looks · from about $118"`);
  - `scenario_missing_price_total_null`;
  - `scenario_spoken_counts_unchecked`;
  - `scenario_v1_board_view_unchanged` (a stored slice-1 board's view equals the v1 fixture shape, with the new keys null or empty).
- [ ] **Step 2:** Run both files and confirm they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Gate, in parallel: `tests/test_boards.py`, `tests/test_mission_present.py`, `tests/test_board_contract.py`, `tests/test_board_routes.py`, `tests/test_find_options.py`. All pass.

### Task 6: Sheet and card — Gemini

**Files:**
- Modify: `chauffeur/templates/components/board_sheet.html` (item and compare builders; footer)
- Modify: `chauffeur/templates/app.html` (`renderBoardCard` only if needed; the server sends the line text)
- Modify: `chauffeur/tools/demo_seed.py` (the `board` seed gains one search-only item from an invented store, and one missing line)
- Modify: `chauffeur/tests/test_board_sheet_render.py`

**Interfaces:**
- **Consumes:** `tests/fixtures/board_view_v2.json` and `board_view_v1.json` only, never the server code.
- **Produces, drawn per spec 4.6 and the builder check in spec 7:**
  - the `.chf-board-fact.is-search` modifier with the `"from search"` suffix;
  - the missing line and the open-page note in the existing muted note row;
  - the placeholder with the store's initial;
  - "about" on totals whose `source` is `'search'`;
  - footers in `<iframe sandbox="allow-popups" srcdoc=...>`, one per entry, at the sheet end;
  - a compare-board missing cell reads `"not found"`;
  - a `Phone` fact with `source 'page'` is a `tel:` link; with `source 'search'` it is plain text with the tag.

- [ ] **Step 1: Write failing node scenarios in `test_board_sheet_render.py`:**
  - `scenario_v2_search_tag_and_missing_line`;
  - `scenario_v2_open_page_note_and_placeholder_initial`;
  - `scenario_v2_total_about`;
  - `scenario_v2_footer_iframe_sandboxed` (the `sandbox` attribute does not contain `allow-scripts`);
  - `scenario_v2_hostile_fact_and_note_render_as_text`;
  - `scenario_v2_compare_missing_cell`;
  - `scenario_v2_phone_tel_only_from_page`;
  - `scenario_v1_fixture_renders_as_before`.
- [ ] **Step 2:** Run it and confirm it fails.
- [ ] **Step 3:** Implement, then run `python tools/build_tailwind.py`.
- [ ] **Step 4:** In Chromium, at phone width (390 px) and on the admin modal, screenshot both fixtures: the default view of option 1 and a close-up of the search-only item. Save the shots to `.work/shots/`. Report the cost: added nodes per item, iframe count, requests.
- [ ] **Step 5:** Gate, in parallel: `tests/test_board_sheet_render.py`, `tests/test_board_contract.py`, `tests/test_demo_capture.py`. All pass.

### Task 7: Merge, real-web runs, landing — Claude

- [ ] **Step 1:** Review each report and diff, run fix rounds, and merge `find-server` and `find-ui` into `search-first`. Rebuild Tailwind after the merge.
- [ ] **Step 2:** Run the merged gate in parallel. These are the union of the files named in Tasks 1 to 6: `test_board_contract`, `test_page_facts`, `test_page_lookup`, `test_find_search`, `test_web_research`, `test_mission_research_key`, `test_find_options`, `test_mission_present`, `test_planned_missions`, `test_settings_registry`, `test_boards`, `test_board_routes`, `test_board_sheet_render`, `test_demo_capture`. The known baseline reds on main are not in this list.
- [ ] **Step 3:** In the served app with the real web and the paid key, run the three goals from spec 5:
  - the concert outfit;
  - the camp, with an invented town near home;
  - the plumber.

  Record for each: pro calls, grounded searches, pages read / walled / timed out, cheap-model calls, wall-clock time, cost. Open each board at phone width and on the admin page: the default view, the search-only item close-up, the compare table and the footer.
- [ ] **Step 4:** Send the owner the outfit board side by side with the 2026-11-28 device run (text only), plus the cost table.
- [ ] **Step 5:** Land:
  1. Merge main and run the gate.
  2. Run `bump_version.py`.
  3. Add the `system_capabilities.md` entry at the top, and commit.
  4. Fast-forward main and push.
  5. Remove the worktrees `find-server` and `find-ui` and their branches.
  6. Send the hub `shipped` note.
  7. Update the `presentation-boards` memory.
