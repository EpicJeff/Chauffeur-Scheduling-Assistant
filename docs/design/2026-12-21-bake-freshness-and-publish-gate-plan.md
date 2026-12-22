# Brief: bake freshness and the Publish gate (Chauffeur, build 608bba)

Worktree: `E:\repositories\Chauffeur-build-608bba`. Run everything from `chauffeur/` with `E:\repositories\Chauffeur\venv\Scripts\python.exe`, HA_BASE_URL unset. Tests are plain scripts: `python tests/test_x.py`. Never run the whole suite.

Read first: `docs/design/2026-12-21-bake-freshness-and-publish-gate.md` (the approved design; it wins over this brief if they differ), `AGENTS.md`, `chauffeur/docs/ui_design_guide.md` (strip and viewer wording/styling).

Do NOT commit, branch, bump `config.yaml` or edit `system_capabilities.md`. Leave changes in the working tree.

Write your full report to `out/report.md` in your job folder (beside `out/result.json`): what changed per file, the root cause you found for task 1 (which light kind, which check, why), every test you ran with its result, and anything you could not do.

## Bugs

1. Editor strip says "Lighting out of date: 1 light" forever. Bake (PC runner or tab) starts, finds nothing to do, ends; strip still stale. Owner house; the light is unknown.
2. Viewer shows every light live after Publish. Publish took the same-lighting-fingerprint shortcut and published with no bake at the atlas key the viewer computes.

## Task 1 — name the root cause first (test-first)

The strip's per-light test is `editorFreshness` in `chauffeur/static/twin/bake/runtime.js` (~line 724): a light is fresh when `currentInputs && e.cheap === cheap[device] && (kind !== 3 || e.scale > 0) && occluders === storedOccluders && every page in present`, plus the `realtimeCurrent` exemption and the `forceRound` resume rule. The runner's test is `pagesStale` / `isStale` in `chauffeur/static/twin/bake/baker.js` (~line 205): kind-3 scale, forceRound, `matchesEntry` (key, location, channel, scale, pages), and grid receipt/rule/layout.

Write a node-driven test `chauffeur/tests/test_twin_bake_freshness_agreement_js.py` (follow the pattern of `tests/test_twin_bake_freshness*` / `tests/test_twin_baker_js.py` for running ES modules under node) that, for each light kind — room lamp, yard light, absolute object lamp (`absolute: true, range: 18`, see `runtime.js` ~line 96), emitter group (point, line, rect), irradiance-scaled sum (`kind: 3`) — runs a complete bake's manifest write path (`signed` in baker.js) and then asks both rules whether the light is current. It must fail on today's code for at least one kind. Candidates to check, in order: occluder hash inputs differ (baker uses `occluderHash(copies, lightSource(atlas.room.plan, l).source, l.range, ...)` on reach-processed lights where `range` is meters; strip uses `lightSource(round, l).range` on the unreached light, and for `absolute` lights `lightSource` multiplies `light.range` by FT — check whether either side feeds a meters range back through it); `plan` differs (`atlas.room.plan` vs `round`); `cheap` computed over a different light list (`inputLights` vs strip `lights`); page integrity; a grid-only re-bake leaving kind-3 `scale` unset. Name the one(s) that split the rules in the report.

## Task 2 — one freshness rule

Add to `chauffeur/static/twin/bake/freshness.js` one exported function, e.g. `lightFreshness({light, entry, expected, manifest, cheap, occluders, present, pageErrors, currentInputs, forceRound, gridLayout, presentGrids})` returning `{fresh: bool, gridFresh: bool, reason: string|null}`. Reasons (exact strings): `never baked`, `model shadows changed`, `page missing`, `page damaged`, `scale missing`, `re-bake pending`, `grid out of date`, `inputs changed`. Use it from `editorFreshness` in runtime.js AND from `pagesStale`/`isStale` in baker.js so a light the strip calls stale is exactly a light the runner re-bakes. Fix the root cause from task 1 at its source (compute occluders the same way on both sides — one helper — rather than loosening the check). Do not change any bake key or hash that would invalidate the owner's existing bakes for lights that are currently fresh, unless the report explains why it must.

Keep green: `tests/test_twin_baker_js.py`, `tests/test_twin_bake_runtime_js.py`, `tests/test_twin_bake_editor_js.py`, `tests/test_twin_bake_editor_keys_js.py`, `tests/test_twin_bake_editor_fix1_js.py` .. `fix4_js.py`, `tests/test_twin_bake_model_occluders_js.py`, `tests/test_twin_bake_model_keys_js.py`, `tests/test_twin_bake_fingerprint_js.py`, `tests/test_twin_bake_legacy_race_js.py`, `tests/test_twin_bake_fixtures_js.py`, `tests/test_twin_bake_tier_key_js.py`, `tests/test_twin_bake_queue_editor_js.py`.

## Task 3 — the strip names the light

In `showProgress` (runtime.js ~384), replace `Lighting out of date: N light(s)` with names: one or two stale lights → `Lighting out of date: <name> (<reason>)[, <name> (<reason>)]`; three or more → `Lighting out of date: N lights` with a `title` tooltip listing `name (reason)` per line. Name = the light's display name from the live layout (marker/entity friendly name or the object's name); fall back to the device id. Keep `Lighting out of date since your edits` unchanged when `editedRound`. Same for the grid line. Test in the agreement test file or a new `tests/test_twin_bake_strip_names_js.py`.

## Task 4 — Publish needs a complete bake at the current key

- `chauffeur/static/twin/editor/status_chip.js` ~line 77: remove `if (snapshot.lighting != null && snapshot.lighting === snapshot.published.lighting) { await send(round, null); return; }`. Publish at once only when `fresh(bake)` (complete manifest at the draft's current atlas key); otherwise go through the existing bake-then-swap paths (queue or in-tab). Check `fresh()` really means "complete at the current key" and that no other path calls `send(round, null)`.
- `chauffeur/services/twin_publish.py publish()`: a `None` key → 409 `Bake this house before publishing.`. Remove the carry-forward branch (`published_bake_key`, `key_for_round`, `same_lighting`, `round_id == published_id`). Keep the complete-manifest + matching-lighting check for a given key. Check `main.py`'s publish route and any other caller (grep `twin_publish.publish`) still work; update callers that relied on the shortcut.
- Tests: update/add in `tests/test_twin_publish.py` (no key → 409; incomplete manifest → 409; complete manifest at key with matching lighting → publishes, stores that key), `tests/test_twin_publish_chip_js.py`, `tests/test_twin_publish_editor_js.py`, `tests/test_twin_status_chip_js.py`. If an existing test asserts the old shortcut, change it and say so in the report with the reason (this design removes it on purpose). Also run `tests/test_twin_bake_queue.py`, `tests/test_twin_bakes.py`, `tests/test_twin_preview_drawer.py`.

## Task 5 — viewer says when there is no bake

In runtime.js readonly `showControls` (~line 301) and `loadPages` (manifest `text === null` branch ~line 761): when the viewer's atlas key has no manifest, a parent on an interactive view sees `This house has no baked lighting yet. Bake and publish in the house editor.` with the existing `house/editor` link (built with `base()`, never root-relative). Non-parents and kiosk panels: no change. Log once to console: `House lighting: no bake at <key>`. Lights stay live as now. Keep the existing partly-stale message for the case where a manifest exists but some lights are stale. Test in `tests/test_twin_bake_runtime_js.py` or a new test.

## Out of scope

Bake keys/atlas math beyond the task-1 root cause, the runner page, bake pruning, any UI outside the lighting strip and viewer status line.

## Report

`out/report.md` as above, plus the exact list of test files you ran and their pass/fail lines.
