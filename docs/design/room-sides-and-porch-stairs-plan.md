# Plan: room and porch side handles, porch stairs

Design: `docs/design/room-sides-and-porch-stairs.md` (approved 2026-12-03).

## Contract (done, Claude)

`chauffeur/static/twin/porch_stairs.js`, pinned by `tests/test_twin_porch_stairs_contract_js.py`:

- `PORCH_STAIR` holds the ranges: width 2 ft up to the side length (default 4), riser 4-8 in (default 7), tread 9-24 in (default 11). It also holds the house-overlap and attach tolerances.
- `stairRef(porch, i)` gives the stair's `id`, else `pstair:<porch>:<i>`. `porchStairs(building)` and `findPorchStair(building, ref)` read through `allPorches` (the flat plan's `porches`).
- `roomSide(room, edge)` returns `{edge, a, b, axis, out, length, middle}`; `out` points away from the room whatever the winding.
- `isHouseSide(building, room, edge)` and `sideHandleEdges(building, room)`: every side of a room, only the open sides of a porch, and none for ghost or proposal rooms.
- `stairSide(building, room, stair)` and `porchStairFrame(building, room, stair)` return `{edge, a, axis, out, length, start}`. A lost stair gives null.

The stair record in `porches_detail[]` (flat plan: `porches[]`) is:

`stairs: [{id?, at:[x,y], width_ft?, riser_in?, tread_in?, treads?, rail?:{style,height_in,materials?}, materials?:{riser?,tread?}}]`

The Python twin of the frame lives in `services/twin_porch_stairs.py` (task 3) and must agree with the JS on the same inputs.

## Tasks

| # | Task | Maker |
|---|---|---|
| 1 | Contract module and test | Claude (done) |
| 2 | Side handles and side drag for rooms and porches | Codex |
| 3 | Porch stair model, ops, follow-on-move, local ops, Argyle | Codex |
| 4 | Shared `stairFlight`, porch stair geometry and picking | Codex (Gemini out until Dec 8) |
| 5 | Porch stair editor: side select, Stairs card, stair handles, Scene tree | Codex |
| 7 | Porch corners: moved to the next build | - |
| 6 | Look check, cost numbers, demo shot, capabilities, version | Claude (runs last) |

### 2. Side handles and side drag (Codex)

- **Files:**
  - `static/twin/editor/handles.js`: a `room_side` descriptor per `sideHandleEdges` at the side middle, carrying `edge`. Joints win ties.
  - Begin, update and finish go through `drag.js`, like `wall`/`room`.
  - `static/twin/editor/local_ops.js`: `moveGesture` takes the selection kind `side` (`{building, room, edge}`). It moves the room joints that lie on the side segment, and its normal is `roomSide().out`.
  - `static/twin/editor/drag.js`: the `side` release sends `move_joints` with every moved joint.
  - `static/twin/editor/editor.css`: a bar handle rotated along the side.
- **Tests:**
  - New `tests/test_twin_room_sides_js.py` (node): descriptors, the gesture's joints including a T-joint, the perpendicular-only drag, the op shape, posts following in the preview, and that a still click sends nothing.
  - New `tests/test_twin_room_sides_live.py`, written by Codex and run by Claude in Chromium: drag a porch side 3 ft (posts follow, one undo), drag a room side, and the porch's house side has no handle.
  - Neighbours: `test_twin_handles_js.py`, `test_twin_local_ops_js.py`, `test_twin_porch_posts_editor_js.py`.

### 3. Porch stair model and ops (Codex)

- **Files:**
  - New `services/twin_porch_stairs.py`: `OPS = ('add_porch_stair', 'update_porch_stair', 'delete_porch_stair')`, validation, the default `at`, frame parity with the JS, and refusals (house side, overlap, ghost or proposal, ranges, lost).
  - Wire it into `services/twin_model_ops.py` (MORE_OPS, words, the batch path where posts are) and normalize on read in `services/twin_model.py` (drop invalid stairs with a note).
  - `services/twin_porch_posts.follow_posts` also carries `stairs[].at` with the same rule as columns.
  - `static/twin/editor/local_ops.js`: `applyLocal` for the three ops, and `followLocalPosts` carries stairs.
  - `services/agent_tools_v2.py`: the ops text line next to the porch posts. The `move_joints` side-drag hint goes here too.
- **Tests:**
  - New `tests/test_twin_porch_stairs_ops.py`: add, update and delete, each refusal, undo, a side `move_joints` that carries stairs and posts, and JS/Python frame parity.
  - Neighbours: `test_twin_porch_posts_model.py`, `test_twin_add_porch_ops.py`, `test_twin_local_ops_js.py`.

### 4. Stair geometry (Gemini)

- **Files:**
  - `static/twin/pad_edge_geometry.js`: factor the flight out of `buildPadEdge` into exported `stairFlight(plan, frame, top0, stair, emit, emitTop)`. The pad output must stay byte-identical.
  - `static/twin/twin_generator.js`: the porch block (near `porchSupportGeometry`) emits each stair. The frame comes from `porchStairFrame`; the top is the porch floor; ground sampling is in world coordinates. Pieces are picked as `porch_stair` with `parentPieceId` set to the porch, like posts. Default materials join the existing batches.
- **Tests:**
  - New `tests/test_twin_porch_stair_geometry_js.py`: step count follows the drop, a flight on grade has one step, and a lost stair draws nothing.
  - Pad parity: `test_twin_stair_top_js.py`, `test_twin_lazy_caps_js.py`, `test_twin_yard_material_slots_js.py`, `test_twin_wet_receivers_js.py`.
  - Gemini takes Chromium shots of a demo porch with stairs.
  - Cost: draws, triangles and programs after settle.

### 5. Porch stair editor (Codex)

- **Files:**
  - `handles.js`: a still click on a porch `room_side` selects `{kind:'porch_side', porch, edge}`. A selected `porch_stair` has a middle handle (slides along the side) and two end handles (width). Each sends `update_porch_stair` on release.
  - New `static/twin/editor/porch_stair_shelf.js`: the Stairs section (Add stairs; Width, Rise, Run, Treads, Rails, material slot rows through `slot_row`) for a porch side and for a stair.
  - `cards.js`: wire the section in.
  - `scene_tree.js`: list stairs under their porch.
- **Tests:**
  - New `tests/test_twin_porch_stairs_editor_js.py`.
  - Extend `test_twin_room_sides_live.py`: add stairs, slide them, drag the side, and the stairs follow.
  - Neighbours: `test_twin_scene_tree_js.py`, `test_twin_porch_posts_editor_js.py`.
  - After any template class change, run `tools/build_tailwind.py`.

### 7. Porch corners: add and remove (moved to the next build)

Owner, 2026-12-03: lands with clipping at the house in the next build. Kept as its starting plan.

Design part 3. Runs after task 5 because both touch `handles.js`. Also: the free-span and overlap checks are per edge, so at a concave corner of an L a stair on one side can overlap a flight on the adjacent side; check overlap across adjacent sides (task 3 review nit 4).

- **Files:**
  - `services/twin_model_ops.py`: `split_wall` takes an optional `to: [x, y]` and moves the new joint there through the normal joint-move path (crossing promotion, `hosts.follow`, `follow_posts`), all in one op. Refuse a split point inside a porch stair's span. In `_merge_joint`, carry stairs on either merged porch side to the nearest point on the merged side, and refuse if one runs off it or overlaps another. Refuse a joint delete that leaves under three corners or a self-crossing outline.
  - `services/twin_porch_stairs.py`: helpers for the span check and the re-attach.
  - `static/twin/editor/local_ops.js`: the local `splitWall` honours `to`; the local joint delete mirrors the stair carry.
  - `static/twin/editor/handles.js`: a `porch_insert` **+** at the quarter points of each `sideHandleEdges` side of a selected porch (none on sides under 4 ft). Tap sends `split_wall` with `at`; a drag previews and sends `split_wall` with `at` and `to`. Alt-click on a porch `joint` handle sends `delete` for that joint (the scene_tools Alt-click defer path must accept `joint` handles of a porch).
  - The porch card's hint line (`porch_post_shelf.js` or the card that holds the porch hint).
  - `services/agent_tools_v2.py`: one line on `split_wall` `to` and joint delete for porch corners.
- **Tests:**
  - New `tests/test_twin_porch_corners.py` (Python): split with `to` is one step and undoes in one; refusals; stairs carried or refused on merge; posts at an added and a removed corner; the house-side corner refuses.
  - New `tests/test_twin_porch_corners_js.py` (node): `+` descriptors (quarter points, open sides only, none under 4 ft), tap and drag op shapes, Alt-click op, local apply matches the server on the same inputs.
  - Extend `test_twin_room_sides_live.py`: drag a **+** 4 ft out to make an L, then Alt-click it away; one undo each.
  - Neighbours: `test_twin_room_sides_js.py`, `test_twin_porch_stairs_ops.py`, `test_twin_porch_posts_model.py`, `test_twin_local_ops_js.py`.

### 6. Finish (Claude)

- Look check in the owner's views: default overview, porch focus, stair close-up.
- Report draws, triangles, programs and bake key.
- Add the `twin-porch-stairs` shot to `tools/demo_capture.py` and `tools/demo_seed.py`.
- Write the `system_capabilities.md` entry and bump the version before the final review.

Reviews: Claude jobs review every task while Gemini is out (until Dec 8).
