# Porch corners and clipped porches: plan

Design: `porch-corners-and-clipping.md` (approved 2026-12-06). Codex builds,
Claude reviews (Gemini out until 2026-12-08). Tests run from `chauffeur/` as
plain scripts with the project venv.

## Piece 1: porch corners

**Task 1. Corner model (Codex).**
- `services/twin_model_ops.py` `split_wall`: optional `to: [x, y]`; after the
  split, move the new joint to `to` in the same op (one undo step), through
  the same joint-move path so hosts and `twin_porch_posts.follow_posts` run.
  Refuse when the split point lies inside a porch stair's span ("Move or
  narrow the stairs first").
- Joint `delete` on a porch corner: stairs on the merged sides move to the
  nearest point on the merged side; refuse with the reason when one would run
  off the side or overlap another. Refuse fewer than three corners and a
  crossing outline.
- Inside-corner stair overlap: any porch outline change (split with `to`,
  joint/side moves) refuses when two stairs' flight footprints overlap in plan
  (`services/twin_porch_stairs.py` helper, mirrored in
  `static/twin/porch_stairs.js`).
- `static/twin/editor/local_ops.js` `splitWall` applies `to` for the preview.
- Argyle tool text (`services/agent_tools_v2.py`): `split_wall (wall, at, to?)`.
- Tests first: `tests/test_twin_porch_corners_ops.py` (new),
  `tests/test_twin_split_wall_js.py` (to case), a split_wall-with-`to` case in
  the parity corpus `tests/test_twin_edit_parity_js.py`; keep green
  `test_twin_porch_stairs_ops.py`, `test_twin_porch_posts_model.py`,
  `test_twin_room_sides_js.py`.

**Task 2. Corner editing (Codex).**
- `static/twin/editor/handles.js`: `porch_insert` handles at the quarter
  points of each open side (none under 4 ft, none on house sides, none on
  ghost/proposal porches); tap sends `split_wall {wall, at}`, drag sends
  `split_wall {wall, at, to}` with corner-drag snapping, typed value, Shift.
  Alt-click a porch corner sends the joint `delete`.
- Porch card hint line (`static/twin/editor/cards.js`).
- Leftovers: `cards.js` porch-side Delete status `?.`;
  `system_capabilities.md` porch stairs Cost line (two steps, not one).
- Tests: `tests/test_twin_porch_corners_js.py` (new, descriptors and ops),
  live case in `tests/test_twin_room_sides_live.py` (drag + out 4 ft into an
  L, Alt-click it away, one undo each).

**Task 3. Piece 1 land (Claude).** Review, look check, version, capabilities,
`em.py land --piece`.

## Piece 2: clipped porches

**Task 4. Hip mitre spike (Codex).** `static/twin/twin_roof.js`: two shed
sections of the same porch whose rectangles overlap at an outside corner and
slope away from perpendicular walls are clipped along the diagonal from the
house corner to the porch corner (derived, nothing stored); fascia and
gutters stop at the mitre. Node tests on the geometry; Claude screenshots.

**Task 5. Clip rule (Codex).** Server `_porch_outline` clips the given
polygon by the level's settled rooms in the pressed wall's frame, keeps the
piece touching the host, snaps, checks sizes; `porch_snap.js porchRect`
mirrors it (replaces `clampAtRooms`). Parity corpus grows: step in the wall,
inside corner, outside corner, U around a bay, two pieces.

**Task 6. Wraparound roofs (Codex).** `add_porch`: Shed on a porch touching
walls on both axes makes one shed per leg (same pitch and eave height), Gable
refuses; mitre wired into the generator and the porch patch scope (tell build
3de682 when this starts).

**Task 7. Piece 2 land (Claude).** Review, live drags, look captures with
cost, version, capabilities, final `em.py land`.
