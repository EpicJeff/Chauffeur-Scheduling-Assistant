# Plan: Background bakes, Draft and Publish

Design: `bake-publish-runner.md` (approved 2026-12-12). There are three pieces. Each lands on its own.

## Piece 1: bakes survive an unfocused or hidden editor

**Task 1 (Codex): bake clock, worker heartbeat, server-trusted lease, no hidden parking**
- New `static/twin/bake/bake_clock.js` exports `sleep(ms)`, `yieldTask()` and `every(ms, fn) -> stop()`.
  - They run on one module Worker, `static/twin/bake/bake_clock_worker.js`. Worker timers are not intensively throttled when the tab is hidden.
  - Where `Worker` is missing (node tests, failed construction), they fall back to `setTimeout`/`setInterval`.
  - `yieldTask()` uses a `MessageChannel` round trip. It never uses rAF or idle callbacks.
  - The worker is created with `versioned('./bake_clock_worker.js')`, the same way `atlas_worker.js` is.
- `bake_lock.js`:
  - The heartbeat uses `every(RENEW_MS)`.
  - At a checkpoint, an overdue renewal (`>= LOST_MS`) no longer throws. It does one awaited `acquire`. Only 401 and 409 are fatal. A network error waits with backoff and stays fatal only after `LOST_MS * 3`.
  - Waits use `sleep`.
- `runtime.js`:
  - `idle()` uses `sleep(50)`, then `yieldTask()` when the document is hidden, and keeps `requestIdleCallback` when it is visible.
  - `retryTick` and `onVisibility` no longer park a bake after 60 s hidden, and a retry no longer waits for the tab to be visible.
  - The auth pause on 401 is unchanged.
- `bake_pass.js`: the default `encodeSumPages` yield uses `yieldTask`.
- `baker.js`: any `setTimeout` wait in the run loop uses `sleep`.
- Resume: a bake that is stopped and restarted skips lights whose pages and manifest entries are already current. A test proves it.
- Tests:
  - A new `tests/test_twin_bake_hidden_js.py`, with a node fake clock and a fake server.
  - It covers: the heartbeat goes through `every`; a delayed heartbeat with a live server lease does not fail the bake; a 409 still fails it; a hidden document still bakes to completion; a stopped and restarted bake does not redo finished lights; the fallback works with no `Worker`.
- Gate: `tests/test_twin_bake_hidden_js.py`, `tests/test_twin_bake_runtime_js.py`, `tests/test_twin_bake_fix1_js.py`, `tests/test_twin_bake_fix2_js.py`, `tests/test_twin_bake_legacy_race_js.py`, `tests/test_twin_baker_js.py`, `tests/test_twin_bakes.py`, `tests/test_twin_bake_editor_js.py`, `tests/test_twin_bake_editor_gate_js.py`.

**Task 2 (EM): live hidden-tab check, review (Gemini), version, capabilities, land piece 1**
- Run the harness editor bake with the tab hidden behind another tab for 15 minutes in headed Chrome. It passes if the bake completes with no lease loss.

## Piece 2: Draft, Preview, Publish

**Task 3 (Codex): published pointer and readers**
- `twin_store` gains `published_id()`, `published()` and `publish(round_id)`. On the first read, the pointer defaults to the current round.
- `_prune_history` keeps the published round.
- `twin_bakes._prune_older` also keeps the published key. The key is recorded at publish from the manifest, keyed by round.
- Non-editor readers use published: `GET /api/house/twin` (with `?draft=1` for parents), the glance, HA room links, and Argyle's read tools. Edits stay on the draft.
- `POST /api/house/twin/publish` and `POST /api/house/twin/draft/reset` ("Back to published"), parents only, with their auth rules.

**Task 4 (Gemini): editor Publish, Preview, Back to published**
- Publish bakes first if needed, then swaps, and cancels on an edit.
- A Preview link opens the viewer on the draft with a badge.
- The state shows on a chip: Draft differs, Publishing, Live.
- Add a demo shot.

**Task 5 (EM): review (Codex), look check (default view, focus, close-up), land piece 2**

## Piece 3: background bake runner on the PC

**Task 6 (Codex): server bake queue and runner token**
- Job records hold the round, key, state and progress. A new job replaces a queued one.
- A parent-scoped runner token made on the admin page.
- Endpoints: claim, progress, finish, cancel.

**Task 7 (Codex): runner page and PC launcher**
- `/house/twin/bake-runner` builds the round viewer-style, bakes with `baker.js`, and reports progress.
- `tools/bake_runner/` holds the headless Chrome launcher and the Scheduled Task install script.

**Task 8 (EM, with Gemini review): editor queue progress, fallback, live end-to-end, land**
- The editor shows queue progress and falls back to "bake in this tab" when no runner is connected.
- Live end-to-end check, then land.
