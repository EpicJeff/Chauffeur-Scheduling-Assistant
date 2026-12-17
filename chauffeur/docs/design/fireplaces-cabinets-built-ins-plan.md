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

# Plan: piece 2, kitchen runs on walls

Design section "Piece 2". Codex implements, Gemini reviews, the manager commits. Task ids on the build page: 6, 10, 11, 12.

## Shared record (all piece 2 tasks build against this)

`building.runs[]` (cap 60), one record per run:

```
{id "run:<n>", kind "kitchen", host {wall, side "left"|"right"}, at,
 elements [ {type, width_in, variant?, upper?, model?} ... ] (1-40),
 style {door "slab"|"shaker"|"raised"|"glass" (shaker), hardware "bar"|"knob"|"cup"|"none" (bar),
        toe_kick bool (true), crown bool (false)},
 uppers {bottom_in 48-60 (54), height_in 12-48 (36)},
 corners {start?, end?: "blind"|"lazy_susan"},
 materials {box, doors, counter, backsplash, hardware, appliance}}
```

- `side` matches room fireplaces (the side of the wall seen from its first joint). Elements are listed left to right as seen from the room facing the wall; `at` is the run's left end, in feet from the wall's first joint. The run's width is the sum of its element widths.
- Element types, width range in inches and default: `base` 9-48 (18; variant `doors`|`drawers`), `sink` 24-48 (36), `dishwasher` 18-24 (24), `range` 24-48 (30), `cooktop` 24-48 (36), `oven_tower` 27-33 (30; variant `oven_micro`|`double_oven`), `fridge` 24-48 (36; variant `bare`|`panel`), `pantry` 12-36 (24), `filler` 1-6 (3). Corner elements are never stored: see Corners.
- `upper` is `{type "cabinet"|"glass"|"shelf"|"hood"|"none"}`. Defaults: `hood` over `range` and `cooktop`, `none` over `oven_tower` and `pantry` (they are tall), `cabinet` everywhere else, including a bridge cabinet over a fridge. `hood` is valid only over `range`/`cooktop`; any upper other than `none` over `oven_tower`/`pantry` is refused.
- `model` (Library model id) is allowed on `dishwasher`, `range`, `oven_tower` and `fridge`; it is fitted to the element box like the fireplace model fit.
- Fixed sizes (constants in both mirrors): counter top 36 in, counter thickness 1.5 in, base depth 24 in, counter depth 25.5 in, upper depth 12 in, tall depth 24 in, toe kick 4 in high and 3 in deep, crown 3 in, bare fridge 70 in high and 30 in deep. Tall elements (`oven_tower`, `pantry`, `panel` fridge) reach the upper top (`bottom_in + height_in`).
- Canonical form drops defaults, as room fireplaces do.

**Structural errors** ghost the record with a reason (unknown or separator wall, no room on that face, empty or too many elements, bad field). **Fit problems never ghost.** `runFit(building, run)` / `run_fit(...)` returns a list of `{element, kind, overrun_in, message}`:
- `wall_end`: the run passes a wall end, less the thickness of the joining wall (the room fireplace start/end rule).
- `door`: an element overlaps a door.
- `sill`: a base element runs under a window whose sill is below the counter top plus thickness (37.5 in).
- `ceiling`: the upper top (plus crown) passes the room ceiling (room flat ceiling, else level ceiling).
- `fireplace` / `run`: overlaps a room fireplace or another run on the same face.
- `corner`: overlaps the corner square owned by another run.

Messages name the element and the inches, e.g. "Dishwasher runs 4 in past the wall end."

**Windows:** an upper that overlaps a window whose head is above the upper bottom is cut back to the window edge; a piece narrower than 9 in is dropped. This is drawn, not an error, and the card lists it ("Upper over the sink stops at the window").

**Corners:** a run end within 1 in of a joining wall's face, where another run on that joining wall's face in the same room also reaches the corner, forms a corner pair. The run with the lower id owns the corner square (base depth by base depth): its end element is drawn as a corner cabinet (`corners.start|end`, default `blind`; `lazy_susan` allowed when both arms are at least 36 in). The other run's end element must start at the owner's base depth from the corner face; if it doesn't, that is a `corner` fit issue. Counters meet on the corner diagonal; backsplashes butt. `runCorners(building)` / `run_corners(...)` returns the pairs.

**Wall face math:** extract the host-frame math from `room_fireplaces.js` / `twin_room_fireplaces.py` (wall line, face point, room on the face, level, clear start/end) into `static/twin/wall_face.js` / `services/twin_wall_face.py`, used by both fireplaces and runs. Room fireplace tests stay green unchanged.

## Task 6: run record, fit, ops, Argyle

- New `static/twin/kitchen_runs.js` and `services/twin_runs.py` (mirrors): constants, canonical form, `recordError`, `runFrame`, `runError` (structural), `runFit`, `runCorners`, `defaultRunAt`, `nextId`, `normalizeRuns`.
- Ops `add_run` (default `at` at the left end of the widest free span; default elements: sink 36 + dishwasher 24 + base drawers 18 when the span holds 78 in, else one base 36), `update_run`, `delete_run`, one undo step each, server (`twin_model_ops.py`) and client (`editor/local_ops.js`), batch preflight like room fireplaces. `runs` joins the pieces list, scopes, patch lists and normalize (`twin_model._pieces`), and wall deletion removes hosted runs as it removes fireplaces.
- Argyle (`agent_tools_v2.py`): `add_run`, `update_run`, `delete_run`, with one prompt line describing the record.
- Tests: `test_twin_runs_contract.py` (Python and JS agree on shared fixtures: canonical form, errors, every fit kind, corner pair, default at), `test_twin_runs_ops.py`, plus `test_twin_room_fireplaces_contract.py`, `test_twin_room_fireplaces_ops.py`, `test_house_tool.py`, `test_twin_edit_parity_js.py`.

## Task 10: run geometry, bake, cost

- New `static/twin/kitchen_run_geometry.js`, called from the generator for every settled run. Parts per element: toe kick, box, door and drawer fronts by `style.door` (slab: flat panel; shaker: frame and recessed panel; raised: frame and raised field; glass: frame and glass pane, uppers only, base falls back to shaker), hardware by `style.hardware`, counter (continuous over base elements, broken at tall ones, sink cut-out with a basin), backsplash (counter top to upper bottom; to the hood bottom behind a range), uppers by type, hood (tapered box and flue to the upper top), crown, appliances (procedural: range with cooktop and oven door, cooktop surface, dishwasher front, oven tower with oven/microwave fronts, bare fridge with French doors; a panelled fridge uses door fronts), corner cabinets and the counter mitre.
- A Library `model` on an appliance element replaces the procedural appliance, fitted to the element box.
- Materials through `materialSlot` like the fireplace body: box and doors default to the `cabinet` kind, counter to `counter`, backsplash to the `shower_tile` look, hardware and appliance to `stainless`. Oven windows, cooktop and glass panes reuse existing shared materials: no new textures, no new programs.
- Merge per material slot across all runs in the house. Overrun parts (from `runFit`) draw in the existing error red, as one extra draw only when an overrun exists.
- Below High: doors and drawers are flat fronts and hardware is skipped.
- Pick kind `run` (selection, focus, visibility, lock).
- Bake stamp `+runs-1` only when a settled run exists.
- Cost report on a 20-door demo kitchen at High and at Low: draws, triangles, programs. Target: about 6 slot draws for all runs, about 3k triangles.
- Tests: `test_twin_run_geometry_js.py` (new: every element type, styles, tiers, window cut, sill run-through, corner pair, overrun red, model fit, merge count), `test_twin_gutter_geometry_js.py` (bake stamps), `test_twin_scene_parity_js.py`, `test_twin_edit_parity_js.py`, `test_twin_room_fireplace_geometry_js.py`.

## Task 11: editor hand path and demo shot

- **Kitchen** tool in the More structure menu (with Fireplace and Chimney): click a wall face in a room to add a run.
- Card: element rows (type, variant, width, upper, model for appliances, move left/right, remove), Add element, Style, Uppers, Corner style when the run owns a corner, material slots, and the fit list in red.
- Handles: slide along the wall. Scene row "Kitchen" under its room. Delete, multi-delete, lock and visibility like room fireplaces.
- Demo: an invented L-shaped kitchen (two runs meeting at a corner, a window over the sink) in `tools/demo_seed.py`, shot `twin-kitchen` in `tools/demo_capture.py`.
- Tests: `test_twin_runs_editor_js.py` (new), `test_twin_room_fireplaces_editor_js.py`, `test_demo_capture.py`, `test_twin_editor_shell_js.py`.

## Task 12: land piece 2

`system_capabilities.md` entry, version bump, final review, the manager's look check (default overview, kitchen room focus, close-up at High and Low), land with `--piece "Kitchen runs"`.

# Plan: piece 3, runs across joined walls

Design section "Piece 3". Codex implements, Gemini reviews, the manager commits. Task ids: 13 (face line), 14 (land).

## Task 13: face line, runs on it

- `wallFaceLine(building, host)` in `static/twin/wall_face.js`, mirrored by `wall_face_line` in `services/twin_wall_face.py`. It returns `{walls: [{wall, offset_ft, reversed, side}], start, end}` in anchor coordinates, or null.
  - It walks both ways from the anchor through walls that pass every link rule (below).
  - `offset_ft` is the anchor coordinate of the wall's first joint. `reversed` means the wall runs against the anchor. `side` is the matching face side, flipped when the wall is reversed.
  - `start` and `end` are the line's clear ends: the existing joining-wall rule, applied only at the true ends and only for walls on this side.
- **Link rules:**
  - shared end point (EPS)
  - collinear (sin of the angle under 1e-3)
  - same face plane within 1/48 ft (the half-thickness offsets agree)
  - same level, not lost, not a separator
  - no other wall at that point with any part on this face's side
- **`wallFaceFrame`'s `start` and `end` change too:** they ignore walls wholly on the far side. Room fireplaces get this, and their contract fixtures may move by half a partition thickness; update them on purpose and list them.
- **`runFrame` / `run_frame`:** clamp the room probe to the line, not the wall. Add `line` to the frame.
- **Fit, cuts and spans:** `runFit`, `runUpperCuts`, `freeSpans`/`defaultRunAt` and corners read the line, not the anchor wall.
  - Openings, fireplaces and runs on any wall of the line count. Map each one into anchor coordinates (`offset ± at`).
  - "Same face" becomes "same face line" (the other's wall is in the line, and its side matches the line's side for that wall).
  - The wall-end check uses `line.start`/`line.end`.
  - Corner pairing tests the line's true end points, not the anchor wall's `a`/`b`.
- **Geometry** (`kitchen_run_geometry.js`) already draws from the frame. Check it reads no anchor-wall length, or openings by `host.wall`. If it does, move that onto the line too.
- **Editor:** the slide handle and gizmo (`handles.js`, `transform_caps.js`) clamp to the line. The card's fit list follows from `runFit`.
- **Tests first:**
  - Contract cases in `tests/test_twin_runs_contract.py` (shared fixtures, both mirrors equal):
    - a face split twice by far-side partitions, the run spanning all three walls, no fit issue
    - a near-side partition stops the line (`wall_end`)
    - a thickness change stops it
    - a bent joint stops it
    - a reversed neighbour wall
    - a door on a neighbour wall gives `door`
    - a window on a neighbour wall cuts the upper
    - a fireplace and a run on a neighbour wall overlap
    - the far-side partition no longer pulls `start`/`end`
  - `tests/test_twin_runs_ops.py`: an `update_run` slide across a joint is accepted. Default `at` picks the full joined span.
  - `tests/test_twin_run_geometry_js.py`: a spanning run draws one continuous counter. Single-wall run output is unchanged.
  - `tests/test_twin_runs_editor_js.py`: the slide handle crosses a joint.
- Gate: those four, plus `test_twin_room_fireplaces_contract.py`, `test_twin_room_fireplaces_ops.py`, `test_twin_room_fireplace_geometry_js.py`, `test_twin_edit_parity_js.py`.

## Task 14: land piece 3

`system_capabilities.md` entry, version bump, final review, the manager's look check (a demo kitchen run across a split wall), land with `--piece "Runs across joined walls"`.
