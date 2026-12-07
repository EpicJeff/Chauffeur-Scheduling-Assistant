# Plan: edit parity for the other part families

Design: `docs/design/edit-parity-families.md` (approved 2026-12-06). Codex implements (Gemini out
until 2026-12-08); Claude writes contracts, reviews, measures and lands. Gemini reviews once back.

Gate tests always named one by one, run from `chauffeur/` with the project venv:
`tests/test_twin_edit_parity_js.py` (corpus, ~2 min), `tests/test_twin_structure_patch_js.py`,
`tests/test_twin_release_patch_js.py`, `tests/test_twin_server_answer_patch_js.py`,
`tests/test_twin_edit_queue_editor_js.py`, `tests/test_twin_check_edits_editor_js.py`,
plus each task's own files. Live Chrome: `tests/test_twin_edit_parity_live.py --house fixture|demo`.

## Piece 1. Wall moves stop freezing

### Task 1. Edit queue gaps (Codex)
- `static/twin/editor/editor.js` `view.isGestureActive` (and the `tools?.dragging() || lot?.dragging()`
  checks at the edit check and correction paths) also cover fixture/effect drags (devices, aim tool),
  terrain drags (`terrain_tools.js`) and library placement drags (`library.js`). One `gestureActive()`
  helper used everywhere.
- `history.perform` lanes: a release followed by its answer settles the view at most once for the
  same plan (no double settle across `localWork` and `queueSceneCorrection`).
- Lot ops (`lot_tools.js` via `op:` at editor.js ~1112) go through the edit queue like other ops
  (local preview, queue push, answer reconciliation), not the direct `applyOpNow` side lane.
- `static/twin/structure_patch.js` room bounds pad by half the wall thickness when collecting walls.
- Tests first: extend `test_twin_edit_queue_editor_js.py` (gesture helper per drag source, single
  settle per release+answer, lot op queued), `test_twin_structure_patch_js.py` (room bounds pad).

### Task 2. Release speed (Codex)
- Measure first on the fixture house (live test, `--house fixture`): local patch, answer patch, yard
  exposure, longest task. Find why the answer differs from the local plan on a plain wall move.
- Answer: if the answer's render key equals the shown plan's, record it as drawn and skip the patch.
  If it differs, patch only owners that differ from the local result (delta scope), not the full
  release closure. Where the difference is a JS/Python contract mismatch (roof follow, rounding), fix
  the local op so the answer equals.
- Yard exposure (`writeWeatherOpen` in the deferred yard task) runs in frame-budgeted slices
  (~8 ms per frame), cancellable by a newer revision; parity readiness waits for the last slice.
- Local patch: profile and remove repeated cold-context work.
- Target, fixture house wall move: total main-thread work under 600 ms, no task over 200 ms.
- Tests first: `test_twin_server_answer_patch_js.py` (equal-render answer installs nothing; differing
  answer patches only differing owners with cold parity), a new sliced-exposure test (slices equal the
  one-shot result; a newer revision cancels), `test_twin_release_patch_js.py` stays green.

### Task 3. Piece 1 review and land (Claude)
Independent review, live measurement before/after, capabilities entry (fix gable-opening wording,
drop the 52-case count), bump, `em.py land --piece`.

## Piece 2. Porch editing is instant
### Task 4. Porch scope (Codex)
Porch-scoped structure patch for add/delete post, screened posts, cancelled post drag, porch stairs,
`porch_beam`, `gable_ends`, room kind to porch. All roofs over one porch are one unit (corner-wrap
porches from build b91fae mitre sibling leg roofs). Corpus cases assert `patch`.
### Task 5. Piece 2 review and land (Claude)

## Piece 3. Roofs, gable windows and objects patch
### Task 6. Roof scope (Codex)
Explicit roof edits, gable-hosted openings (live during drag), hosted `set_object` scale/rotate,
`move_joints`. Corpus cases assert `patch`.
### Task 7. Piece 3 review and land (Claude)

## Piece 4. Stairwells and site edits patch
### Task 8. Stairwell and site scope (Codex)
Stairwell owners join the scope instead of falling back; auto-terrace joints; site edits regenerate
touched yard parts and re-base only buildings whose ground changes.
### Task 9. Piece 4 review and final land (Claude)
