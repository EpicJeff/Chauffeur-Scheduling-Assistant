# Plan: piece 1, room fireplaces and mantel ends

Design: `docs/design/fireplaces-cabinets-built-ins.md` (approved 2026-12-16). Pieces 2 to 5 get their own plan sections when piece 1 lands.

Makers: Codex implements every task. Gemini reviews each one (Claude reviews when Gemini is out). The manager commits.

## Task 1: shared fireplace body, porch output identical, then mantel and hearth ends

- **New** `static/twin/fireplace_body.js`. Move the porch fireplace body out of `static/twin/twin_generator.js`: the `if (fireplaceFrames.length)` block, about lines 5688 to 6450. That covers the body box with its firebox recess and router, the top cells (sloped and flat capping), mantel, hearth, battens, slot materials and refs, emit, and the bump-out shed roof.
  - Shape: `buildFireplaceBody(ctx, input)`. `ctx` carries everything the generator closure provides today (THREE helpers, `mesh`, `tagPart`, `mergeParts`, `material`, `materialSlot`, `mat`, `plain`, `surfaceRef`, `materialKit`, `tier`, `materials`, the section and roof helpers). `input` is `{frame, parsed, floor, cells, placement, faces, obstacles, ref, seed, group, bakePrefix}`.
  - The generator keeps porch-specific frame building and calls the module.
- **Gate 1:** porch output is unchanged. Capture a geometry fingerprint before the move (positions, normals, uvs, material slot and bake part per mesh) on the fixtures in `tests/test_twin_porch_fireplace_geometry_js.py`: inset, bump-out, flattened shed, too deep, model insert, battens and flat ceiling. The fingerprint must be equal after the move. Add the check as a test.
- **Then mantel and hearth ends.** `fireplaceEnds(frame, obstacles)` returns `{left, right}` in feet. Each side overhangs by `mantelOverhangFt` (hearth: `hearthOverhangFt`). An obstacle within that distance of the body's side, in the mantel's height band (hearth: floor band), cuts that side's overhang to the gap, clamped at 0. On porches the obstacles are corner posts, porch side frames and screens, and the porch polygon edges. Python has no mirror, because this is geometry only.
- **Bake stamp** `+mantel-ends-1` only when some settled porch fireplace's overhang is actually cut (`static/twin/bake/key_inputs.js`).
- **Tests:** `test_twin_fireplace_body_js.py` (new: the fingerprint, plus ends at a corner post, a side frame and an open edge with no cut), `test_twin_porch_fireplace_geometry_js.py`, `test_twin_porch_framing_js.py`, `test_twin_gutter_geometry_js.py` (bake stamps), `test_twin_scene_parity_js.py`, `test_twin_edit_parity_js.py`.

## Task 2: room fireplace record, ops, Argyle

- **New** `static/twin/room_fireplaces.js` and `services/twin_room_fireplaces.py`, mirroring each other the way the porch fireplace pair does.
  - Record: `building.fireplaces[]`, `{id "fire:<n>", host {wall, side "left"|"right"}, at, placement "breast"|"flush", width_ft, depth_ft, surround_ft, firebox, mantel?, hearth?, model?, fire, materials}`. Ranges come from `PORCH_FIREPLACE`. Canonical form drops defaults. Cap 40.
  - `roomFireplaceFrame(building, fp)` returns `{wall, room, level, face[2], inward[2], along[2], length, depth_ft, floor, exterior, placement}`, using the hosts' wall-face math.
  - `roomFireplaceError(building, fp)` returns null or a sentence. It covers an unknown wall, flush on an interior wall, no room on that face, out of the wall span less the thickness of the joining walls, and overlap with an opening or another fireplace on that wall, in plan along the wall: a breast against any opening whose sill is below the breast top, a flush one against any opening on the wall.
- **Ops:** `add_fireplace` (with a default `at` at the free centre), `update_fireplace` and `delete_fireplace`, in `services/twin_model_ops.py` and `static/twin/editor/local_ops.js`, with one undo step. Normalize in `twin_model._pieces` (ghost with a reason on error). Add `fireplaces` to the pieces list, the scope and patch lists, and the deletion of a wall's hosted pieces, alongside how openings are handled.
- **Argyle** (`services/agent_tools_v2.py`): `add_fireplace`, `update_fireplace`, `delete_fireplace`, with a model that has no fire point refused, as porch fireplaces do.
- **Tests:** `test_twin_room_fireplaces_contract.py` (Python and JS give the same answers on shared fixtures), `test_twin_room_fireplaces_ops.py`, plus `test_twin_porch_fireplaces_ops.py`, `test_house_tool.py` and `test_twin_edit_parity_js.py`.

## Task 3: room fireplace geometry, fire and bake

- **Generator:** for each settled `building.fireplaces[]` record, build its frame and call `buildFireplaceBody`.
  - Breast: the body sits on the room side.
  - Flush: the body face sits on the wall face. The firebox recess goes into the wall, and an Outside chase stands outside the wall from the foundation bottom to the wall top. The wall is cut at the firebox opening, through the same cut path that openings use (as a virtual opening: `at`, firebox width, sill at the hearth base, head at the firebox top).
  - Top: the room flat ceiling, otherwise the level ceiling, otherwise the roof underside cells, all through the shared top-cell code.
  - Obstacles for the ends: walls meeting the host wall near the fireplace.
- **Defaults:** Upper uses the room's wall finish role.
- **Pick kind** `room_fireplace`, so selection, focus, visibility and lock work.
- **Fire:** flames, embers, smoke, the light and the emitters through `effects/fireplace_fixtures.js` and `live/emitters.js` (the fireplace list gains the room ones).
- **Bake stamp:** `+room-fireplaces-1` when a settled one exists, and `+fireplace-model-fit-1` when one uses a model.
- **Cost report:** draws and triangles for a breast and a flush fireplace on demo data.
- **Tests:** `test_twin_room_fireplace_geometry_js.py` (new: breast, flush chase and wall cut, flat ceiling, vaulted roof, mantel ends at a room corner), `test_twin_fireplace_light_js.py`, `test_twin_emitters_js.py`, `test_twin_gutter_geometry_js.py`, `test_twin_scene_parity_js.py`, `test_twin_edit_parity_js.py`.

## Task 4: editor hand path and demo shot

- **Tool:** a **Fireplace** tool next to Door and Window (`editor/draw.js`). Clicking a wall face in a room adds one on that face. A refusal shows its sentence.
- **Card:** reuse `editor/porch_fireplace_shelf.js` fields, through a shared field builder, with Placement Breast/Flush. Flush is disabled on interior walls, with the reason shown.
- **Add chimney above:** places the existing chimney piece over the body when the wall is exterior.
- **Handles:** slide and width (`editor/handles.js`).
- **Scene row** "Fireplace" under its room, with search, visibility and lock. Delete.
- **Demo:** an invented living-room breast fireplace in `tools/demo_seed.py`, plus shot `twin-room-fireplace` in `tools/demo_capture.py`.
- **Tests:** `test_twin_room_fireplaces_editor_js.py` (new), `test_twin_porch_fireplaces_editor_js.py`, `test_demo_capture.py`.

## Task 5: land piece 1

`system_capabilities.md` entry, the version bump, the final review, the manager's own look check (default overview, room focus and close-up, with before/after of the porch corner mantel) and landing with `--piece`.
