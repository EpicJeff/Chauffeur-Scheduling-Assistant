# Bake fixes: plan

Design: `2026-12-23-twin-bake-fixes.md` (approved 2026-12-23). All paths below are under `chauffeur/`.

## Piece 1: Bake lighting always does something you can see

**Task 1. Right bake, honest finish, one pass** (Codex)
- `services/twin_bakes.py`: `editor_manifest()` returns `{key, manifest}` for the current house: the newest manifest, complete or not, whose round has the same saved lighting as the current round; otherwise `latest_manifest()`. `main.py` `GET /api/house/bakes` uses it.
- `static/twin/bake/runtime.js`: `mountBake(..., {forceRound})` makes the automatic first run the forced one. `state().settled` is true only after a run ended with nothing stale and `settle()` returned.
- `static/twin/bake_runner.js`: a forced job passes `forceRound: job.id`, so it bakes once and a re-queued job resumes. The job returns only when settled and the manifest is complete. A run that ends any other way starts once more, then fails with a reason; it never waits forever. `finish` sends `baked` (lamps baked by this job).
- `services/twin_bake_queue.py`, `main.py`: `finish` accepts optional integer `baked`, stored on the job.
- Tests: `test_twin_bakes.py`, `test_twin_bake_queue.py`, `test_twin_bake_runner_page_js.py`, `test_twin_bake_runtime_js.py`.

**Task 2. A result that stays** (Codex)
- `static/twin/editor/bake_queue.js`: the queue holds `result()`, so it survives a view rebuild. Cleared by the next press and by a new round.
- `runtime.js`: the strip shows it. Baked N lamps; Already up to date; Cancelled; Failed and why. Covers the PC and in-tab paths.
- Tests: `test_twin_bake_queue_editor_js.py`, `test_twin_bake_runtime_js.py`.

**Task 3. Live check, review, land** (Claude, review by another maker)
- The reproduction becomes a live test beside `test_house_twin_bake_live.py`: bake, edit, bake, undo, press. Plus a failed job, a cancelled job and an edit that does not affect lighting.
- Capabilities entry, version bump, final review, land as a piece.

## Piece 2: a faster bake

**Task 4. Baseline with the owner's models, and the raw save** (Claude)
- Read-only private copy of the imported models; rerun the timing. Measure raw lamp saves (size, time, plain or light compression) and choose where they live.

**Task 5. Raw lamp saves, background page compression** (Codex)
- `bake/baker.js`, `bake/worker_codec.js`, bake routes. Pages stay in memory and are compressed by an encoder pool. The manifest names a lamp only once its pages are stored. A restart reads the raw saves and does not re-render those lamps.

**Task 6. No idle waits, one scene per lamp, no hidden drawing** (Codex)
- `bake/bake_pass.js`, `bake/grid_pass.js`, `bake/runtime.js`, `bake_runner.js`. Editor-tab baking still yields.

**Task 7. Compare, time, land** (Claude, review by another maker)
- Old and new bakes compared page by page, stop and resume, full house and one-lamp timing before and after.
