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

# Plan: piece 4, built-ins

Design section "Piece 4". Codex implements, Gemini reviews, the manager commits. It lands in two parts, each usable alone:

- **4a, Fireplace stone band and full mantel** (tasks 15, 16): any room or porch fireplace gets a stone band and a full mantel. Lands as `--piece "Fireplace stone band and full mantel"`.
- **4b, Built-ins** (tasks 7, 17, 18, 19): the built-in run kind, presets, fill, geometry, tool and card. Lands as `--piece "Built-ins"`.

## Task 15: stone band and full mantel (4a)

- **Record** (both fireplace kinds, through `porch_fireplaces.js` / `twin_porch_fireplaces.py`, which room fireplaces already parse through):
  - `band_in` 0-12 (0), the design's `surround.border_in`. Dropped from the canonical form at 0.
  - `mantel.style` `shelf` | `full` (`shelf`), dropped at `shelf`.
  - `update_fireplace` and the porch fireplace update op accept both; Argyle's prompt line names them.
- **Band:** with `band_in` > 0 the surround slot draws only a band of that width round the firebox opening (both sides and the top). The rest of the face, up to the top, takes the Upper material. At 0 the output is byte-identical to today.
- **Full mantel** (mantel slot, real geometry at every tier):
  - two legs, 6 in wide, standing just outside the band (or the firebox margin when there is no band), from the hearth top (or floor) to the shelf underside, 2 in proud of the face
  - a frieze between the legs' outer edges, from the band top (or opening top plus margin) to the shelf underside, 1 in proud; skipped when that gap is under 2 in
  - the shelf as today, overhanging the legs' outer edges by `mantelOverhangFt`; the mantel-ends rule (`fireplaceEnds`) applies to the leg outer edges and the shelf
  - a full mantel without a `mantel` record uses the mantel defaults
- **Cost:** no new draws (band and legs reuse the surround, upper and mantel slots), no new programs. Report the triangle delta for a breast room fireplace with band 4 and full mantel.
- **Bake stamp:** `+fireplace-full-1` only when a settled fireplace (room or porch) has `band_in` > 0 or a full mantel.
- **Card:** `editor/fireplace_fields.js` (shared by both cards) gains Stone band (in) and Mantel style (Shelf / Full).
- **Carried nit:** `static/twin/editor/local_ops.js` ~436 `splitWall` uses `pointAt > at + 1e-9`, matching the server's EPS band.
- **Tests:** `test_twin_porch_fireplaces_contract.py` and `test_twin_room_fireplaces_contract.py` (canonical form, clamps, both mirrors); `test_twin_porch_fireplaces_ops.py`, `test_twin_room_fireplaces_ops.py`; `test_twin_fireplace_body_js.py` (band and full mantel parts, mantel ends on legs); `test_twin_porch_fireplace_geometry_js.py` (all 124 fingerprints unchanged); `test_twin_room_fireplace_geometry_js.py`; `test_twin_room_fireplaces_editor_js.py`, `test_twin_porch_fireplaces_editor_js.py`; `test_twin_gutter_geometry_js.py` (stamp); `test_twin_local_ops_js.py` (the split nit).

## Task 16: land 4a

Caps entry, version bump, demo living-room fireplace with band 4 and a full mantel (seed change, shot recaptured), the manager's look check, final review, `land --piece`.

## Shared record for 4b

A built-in is a run with `kind: "built_in"` in `building.runs[]`, parsed by `kitchen_runs.js` / `twin_runs.py`. New fields: `fill` (bool, false), `top` (`"ceiling"` or `{height_in 48-144}`; default `"ceiling"`), `style.face_frame` (bool, true for built-ins; ignored for kitchens). `uppers` and `corners` are kitchen-only and refused on built-ins. Materials: `box, doors, top, back, seat, hardware, appliance`.

**Lower types** (width range in inches and default; depth; lower top height):

| type | width | variants | depth | top |
|---|---|---|---|---|
| `cabinet` | 9-48 (24) | doors, drawers | 15 | 30 |
| `shelves` | 12-48 (30) | | 12 | 30 |
| `tall` | 12-36 (24) | | 15 | run top |
| `bookcase` | 12-48 (30) | | 12 | run top |
| `desk` | 30-72 (42) | | 24 | 30 |
| `seat` | 24-96 (48) | cubbies, drawers, doors, open | 18 | 18 |
| `media` | 36-96 (60) | doors, open | 18 | 24 |
| `laundry` | 27-66 (60) | side_by_side (needs 54+), stacked | 30 | 40 (side_by_side, counter), 80 (stacked, no counter) |
| `hook_rail` | 12-96 (36) | | 1 | none |
| `filler` | 1-6 (3) | | the deeper neighbour | run top |

**Upper types:** `cabinet`, `glass`, `shelf`, `stacked`, `panel`, `cubbies`, `lockers`, `hooks`, `none`. Default per lower: cabinet → cabinet, shelves → shelf, desk → shelf, seat → none, media → panel, laundry (side_by_side) → cabinet, everything else → none. `tall`, `bookcase`, `filler`, `hook_rail` and stacked laundry take only `none`. Depth 12 in, except lockers 15 in.

- **Upper start:** open uppers (`shelf`, `panel`, `cubbies`, `lockers`, `hooks`) start on the lower top. Closed uppers (`cabinet`, `glass`, `stacked`) start 18 in above it; over a `seat` or a side-by-side `laundry` that gap gets a back panel (the nook bench; the laundry splash panel). Every upper ends at the run top. `stacked` splits into a lower tier and a top tier of min(18 in, a third of its height).
- **Hook rail:** a 5 in board at 64 in (centre) with hooks every 8 in. `hooks` upper: a back board from the lower top to 72 in with the same rail.
- **Run top:** `"ceiling"` = the room flat ceiling, else the level ceiling; under a vaulted room, the lowest ceiling point over the run, and the card says so. Crown on a ceiling-height run is a scribe crown (no gap). A fixed top over the ceiling is a `ceiling` fit issue.
- **Fill:** with `fill` on, the run's drawn span is the free span on the face line holding `at`, between the line's clear ends, doors, fireplace bodies (breast width) and other runs, excluding itself. `at` stays the probe point; the drawn start is the span start. Elements without `width_in` share what is left equally; their width may exceed the type maximum. New fit kind `fill`: no free span at `at`, or a shared element below its type minimum (the message names it). Two fill runs in one span overlap: a `run` fit issue. Without `fill`, every element needs `width_in` (the defaults fill it in).
- **Windows:** uppers cut at a window as in kitchens. A lower whose top is under the sill passes under it. A `tall`, `bookcase`, `filler` or stacked laundry that crosses a window is a `window` fit issue.
- **Corners:** built-ins never own a corner. At a corner pair involving a built-in, the higher id must start at the lower id's depth (built-in depth = its deepest element) or it's a `corner` fit issue; kitchens keep their own rule between kitchens.
- **Face frame:** 1.5 in stiles at both run ends and between columns, each to its column's height; a 1.5 in rail under the crown across columns that reach the run top; in the doors slot.
- **Presets** (`builtInPreset(building, wall, side, name, at?)` / `built_in_preset(...)` returns a list of run records, ids unassigned):
  - `bookcase_wall`: fill; bookcase, media 60 with panel, bookcase.
  - `fireplace_alcoves`: two fill runs, one in the free span each side of the nearest fireplace on this face line, each one cabinet (doors) with a shelf upper. Refused with a message when the face has no fireplace.
  - `mudroom_bench`: seat 48 cubbies with lockers; top 84.
  - `laundry_wall`: fill; tall, laundry side_by_side 60 with cabinet, tall; crown on.
  - `nook_bench`: seat 60 drawers with stacked.
  - `window_seat`: seat 48 drawers, centred under the nearest window on the face if there is one.
  - `desk`: cabinet drawers 18, desk 42, cabinet drawers 18, all with shelf uppers.
  - `hook_rail`: hook_rail 36, no face frame.

## Task 7: built-in record, fit, presets, ops, Argyle (4b)

- `kitchen_runs.js` / `twin_runs.py`: the record above, canonical form, `recordError`, `runFit` with fill, the new fit kinds, the window and corner rules. `runSpan(building, run)` / `run_span(...)` returns the drawn span (fill or summed widths) and every element's width; fit, cuts and geometry use it.
- `builtInPreset` in both mirrors.
- Ops: `add_run` takes `kind` and an optional `preset` (a preset that makes two runs is one op and one undo step); `update_run`, `delete_run` unchanged in shape. Server and client.
- Argyle `add_run` with `kind: "built_in"` and `preset`; one prompt line.
- Tests first: `test_twin_runs_contract.py` (every lower and upper type, refusals, fill share, fill following a moved fireplace, `fill` issue, window issue, corner butt rule, each preset), `test_twin_runs_ops.py` (preset add as one step, fill update), `test_house_tool.py`, `test_twin_edit_parity_js.py` (a built-in case in the corpus).

## Task 17: built-in geometry, bake, cost (4b)

- `kitchen_run_geometry.js` draws built-ins through a new `static/twin/built_in_parts.js` (part builders per type), merged in the same per-level slot batches as kitchens. New slots `top`, `back`, `seat` only; the rest share kitchen slots. Seat defaults to a wood kind, top and back to the box material, appliance to a white appliance finish (no new texture).
- Procedural front-loaders (box, round door, control strip) or a Library model fitted to the bay.
- Below High: flat fronts, no pulls, no hooks.
- Bake stamp `+built-ins-1` only when a settled built-in exists.
- Cost on the demo at High and Low: draws, triangles, programs; the Kitchen card's cost line covers built-ins too.
- Tests: `test_twin_run_geometry_js.py` (every type, stacked, nook back, face frame, scribe crown, vaulted top, window rules, fill after a fireplace move, merge count, Low), `test_twin_gutter_geometry_js.py` (stamp), `test_twin_scene_parity_js.py`.

## Task 18: editor and demo (4b)

- **Built-in** tool in the More structure menu: click a wall face, then a preset picker (Fireplace alcoves only when the face has a fireplace).
- `run_shelf.js` shows built-in types and fields: Fill space, Top (Ceiling or a height), Face frame, the built-in slots. Scene row "Built-in". Handles, delete, multi-delete, lock and visibility as kitchens.
- Demo (invented data): a living-room fireplace wall with alcove built-ins (band and full mantel from 4a) and a mudroom bench; shots `twin-built-ins` and `twin-mudroom`.
- Tests: `test_twin_runs_editor_js.py`, `test_demo_capture.py`, `test_twin_editor_shell_js.py`.

## Task 19: land 4b

Caps entry, version bump, the manager's look check (overview, room focus, close-ups at High and Low), final review, `land --piece "Built-ins"`.

# Plan: piece 5, islands and kitchen details

Design section "Piece 5". It lands in two parts, each usable alone:

- **5a, Islands and peninsulas** (tasks 8, 20, 21, 22): free-standing islands in a room, and a counter extension on legs off a wall run's end. Lands as `--piece "Islands and peninsulas"`.
- **5b, Kitchen uppers and hoods** (tasks 23, 26) and **5c, Kitchen appliances and storage** (tasks 25, 28): the design's kitchen details, in two landings. See "Kitchen details (5b and 5c)".

Makers: Codex implements from 18 Dec 00:00, Gemini reviews. Until then Gemini implements and Claude reviews. The manager commits.

## Shared record for 5a

**Island.** A run of `kind: "island"` in `building.runs[]`, parsed by `kitchen_runs.js` / `twin_runs.py`, so it shares the card, slots, ops, scene row and geometry module with kitchens.

```
{id "run:<n>", kind "island", host {floor: <room id>}, at [x, y],
 rotation 0-360 (0), faces "front"|"both" ("front"),
 seating {side "back"|"left"|"right"|"none" ("back"), overhang_in 6-24 (12)},
 ends {left, right: "panel"|"waterfall"|"legs"|"none" ("panel")},
 elements [...], style {...}, materials {box, doors, counter, hardware, appliance}}
```

- `at` is the island's plan centre in feet (the counter footprint's centre). `rotation` is degrees, counter-clockwise in plan. At 0 the front faces -y: the elements run left to right along +x as seen by a person standing in front.
- **Elements** use the kitchen types except the tall ones: `base`, `sink`, `dishwasher`, `range`, `cooktop`, `filler`. `oven_tower`, `pantry` and `fridge` are refused on an island with a message. Uppers are refused (every element's upper is `none`, dropped in the canonical form). `uppers`, `corners`, `fill`, `top` and `host.wall` are refused.
- **Box:** base depth 24 in from the front. `faces: "both"` adds a second row of `base` doors behind, back to back, one per front column at the same width, 24 in deep (so the box is 48 in). Behind an appliance column the back row is a plain panel.
- **Counter:** covers the box plus 1.5 in overhang on every side, except the seating side, which overhangs `overhang_in`. Seating on `back` with `faces: "both"` is refused ("Seating on the back needs a one-sided island."). `seating.side: "none"` overhangs 1.5 in all round.
- **Ends:** `panel` is a full-depth end panel from the floor to the counter underside (doors slot, like the panelled fridge sides). `waterfall` is a counter-thickness slab in the counter slot from the counter down to the floor, covering the counter depth. `legs` is a furniture-style end: the counter overhangs that end by 5 in (3.5 in leg + 1.5 in), and two 3.5 in square legs (box slot) stand just outside the box end, flush with the box front and back, with a 4 in apron under the counter between them; where the seating side is that end, the legs stand at the overhang's outer corners instead. `none` leaves the box end bare.
- **Fit** (`runFit` on islands, same `{element, kind, overrun_in, message}` shape):
  - `room`: any part of the counter footprint outside the host room's polygon. Drawn red, as other overruns.
  - `walkway`: the clear distance from the counter edge to a wall face, a wall run's counter or front, or another island's counter is under 36 in. One issue per side with the shortest gap in the message ("Walkway behind the island is 30 in; 36 in is the usual minimum."). Not drawn red: card only. Sides that touch a wall or a run within 1 in are a peninsula and are skipped.
  - `overlap`: the counter footprint overlaps another island, a wall run's footprint or a room fireplace body. Drawn red.
- Islands are not on any wall face: every wall-face consumer (`freeSpans`, `runCorners`, fit of wall runs, `faceWindows`, `wallFaceLine` users, slide handles) skips `kind: "island"`. A wall run's walkway is not checked (only islands report it).
- **Room edits:** deleting the host room deletes its islands, as wall deletion deletes runs. Moving or reshaping the room leaves the island where it is; fit shows any overrun. `at` must be a finite plan point.
- `islandFrame(building, run)` / `island_frame(...)`: `{room, level, floor, centre, along, inward, footprint [4 points], box {lo, hi} in island coordinates, counter {lo, hi}}`. Geometry and fit both read it. The floor height comes from the room's level elevation plus its floor offset, as the model floor host does.

**Peninsula (counter extension on a wall run).** A new optional field on kitchen runs only:

```
extension {end "start"|"end", length_in 12-72 (36)}
```

The counter continues past that end of the run, along the face line, by `length_in`, over an open underside, with a 4 in apron under it and two 3.5 in legs at its outer corners (box slot). It counts in the run's span for fit (wall end, door, fireplace, run, corner), but not for elements; nothing stands under it. The backsplash stops at the last element. Refused on built-ins and islands.

## Task 8: island and extension record, fit, ops, Argyle (5a)

- `kitchen_runs.js` / `twin_runs.py`: the record above, canonical form, `recordError` refusals, `islandFrame`, island `runFit`, `runError` (no room), `extension` on kitchen runs (`runSpan` and `runFrame` include it; `runFrame` gains `extension {lo_ft, hi_ft}`), and the wall-face consumers skipping islands.
- Ops: `add_run` with `kind: "island"` takes `host.floor` and `at`; default elements `sink 36, dishwasher 24, base drawers 18`, or `base 36` when the room's short side is under 10 ft. `update_run` and `delete_run` unchanged in shape; `kind` stays fixed. Room deletion removes its islands (server and client). Batch preflight as for runs.
- Argyle: `add_run` with `kind: "island"`, `room`, `at` (omitted: the room's centre), and the island fields; one prompt line.
- 4b follow-up: **Fill off** anchors at the obstacle end, not the face start, so a single alcove keeps its gap away from the chimney breast. Contract case for it.
- Tests first: `test_twin_runs_contract.py` (island canonical form, refusals, every fit kind, the peninsula skip, frame at 0/90/37 degrees, extension span and fit, islands skipped by wall-face consumers, fill-off anchor), `test_twin_runs_ops.py` (add island, rotate, room delete removes it, extension update), `test_house_tool.py`, `test_twin_edit_parity_js.py` (an island case and an extension case in the corpus).

## Task 20: island and extension geometry, bake, cost (5a)

- `kitchen_run_geometry.js` draws islands and extensions in the same per-level slot batches as kitchens; no new slots.
  - First pin the current wall run output: a fingerprint test over the existing geometry fixtures (positions per slot). Any refactor that lets elements be drawn in an island frame must keep those fingerprints identical.
  - The island frame is a matrix from `islandFrame` (front-left of the box at the floor, x along, z inward), so the element part builders draw island columns as they draw wall columns.
  - Back row (`faces: "both"`): base doors facing the back, a plain panel behind appliances. One-sided islands: a finished back panel in the doors slot.
  - Counter with per-side overhangs and the sink cut-out, ends (`panel`, `waterfall`, `legs` with apron), extension counter, apron and legs.
  - Overrun red for `room` and `overlap` and for the extension's wall-run fit kinds.
- Pick kind stays `run`; selection, focus, visibility and lock work for islands.
- Bake stamp `+islands-1` only when a settled island or extension exists.
- 4b follow-ups: `runTop` uses the lowest ceiling over the built-in's footprint (eave bevel), and the Low bare fridge gets its door split line.
- Cost on a demo island (sink, dishwasher, drawers, seating back, waterfall left, legs right) at High and Low: draws, triangles, programs. Target: no new draws when a kitchen already exists, 0 new programs.
- Tests: `test_twin_run_geometry_js.py` (wall run fingerprints unchanged, island at 0 and 90 degrees, both faces, each end, seating overhang, extension legs and apron, red for room and overlap, Low), `test_twin_gutter_geometry_js.py` (stamp), `test_twin_scene_parity_js.py`.

## Task 21: editor and demo (5a)

- **Island** tool in the More structure menu: click a room floor to add an island centred on the click.
- Card (`run_shelf.js`): the kitchen element rows (tall types hidden), Faces, Seating side and overhang, Ends left and right, Rotation, the kitchen style and slots, the fit list (walkway lines as warnings, not red). The kitchen card gains **Counter extension** (none, start, end) and its length.
- Handles: move in plan and rotate (the model gizmo's move and rotate, snapped to 15 degrees, Shift for free). Scene row "Island" under its room. Delete, multi-delete, lock and visibility as kitchens.
- 4b follow-up: a regression test that a picker dismissal still swallows the closing canvas press.
- Demo (invented data): an island in the demo kitchen, and an extension on one run; shot `twin-island`.
- Tests: `test_twin_runs_editor_js.py`, `test_demo_capture.py`, `test_twin_editor_shell_js.py`.

## Task 22: land 5a

Caps entry, version bump (check main's `config.yaml` first), the manager's look check (overview, kitchen focus, island close-up at High and Low), final review, `land --piece "Islands and peninsulas"`.

## Kitchen details (5b and 5c)

The design's kitchen details land in two parts, each usable alone. Each part is one implementation task (record, both mirrors, geometry, card, Argyle line) and one landing task. The manager runs Tailwind and the demo capture (Codex's sandbox can't).

- **5b, Kitchen uppers and hoods** (task 23, land task 26): stacked uppers to the ceiling, the wood chimney hood, a counter hutch, an appliance niche, floating shelves and the full-height backsplash. Lands as `--piece "Kitchen uppers and hoods"`.
- **5c, Kitchen appliances and storage** (tasks 25, 33, 31, 32, land task 28): rangetop, pull-forward section with fluted fillers, farmhouse sink, beverage fridge, wine column, appliance bay and fridge alcove panels. Lands as `--piece "Kitchen appliances and storage"`.

All new fields are kitchen-run only (islands take the ones named below); canonical form drops defaults; Python and JS mirrors agree on shared fixtures.

### Task 23: kitchen uppers and hoods (5b)

**Record.**
- New upper types on kitchen elements: `stacked`, `chimney_hood`, `hutch`, `niche`, `floating_shelf`.
  - `stacked`: allowed wherever `cabinet` is. Bottom at `uppers.bottom_in`, top at the room ceiling (`runTop` with `"ceiling"`, so the lowest ceiling over the footprint). Two tiers: the top tier is min(18 in, a third of the height). Crown on it is a scribe crown. A `ceiling` fit issue only if the ceiling is under `uppers.bottom_in + 24 in`.
  - `chimney_hood`: allowed over `range` and `cooktop` (and `rangetop` in 5c). Default stays `hood`.
  - `hutch`: allowed over `base` only. Stands on the counter: 15 in deep, from the counter top (36 in, `SIZES.counter_top_in`) to the upper top (`bottom_in + height_in`, or the ceiling when a neighbouring upper is `stacked`). Glass doors when `style.door` is `glass`, otherwise the door style.
  - `niche`: allowed where `cabinet` is, width 24 in or more (narrower is a refusal with a message). An upper cabinet with an open bay 18 in high at its bottom (the microwave niche), doors above.
  - `floating_shelf`: allowed where `cabinet` is. Two 2 in thick, 10 in deep boards at `bottom_in` and `bottom_in + 16`, no brackets visible. The board spans the element; adjoining floating shelves merge into one board.
- New run field `backsplash: "uppers" | "full"` (`"uppers"`), kitchen runs only: islands and built-ins refuse it. `full`: above every element whose upper is `none`, `shelf`, `floating_shelf` or `chimney_hood`, the backsplash runs to the ceiling (`runTop` ceiling); behind a chimney hood it runs round the hood to the ceiling. Behind cabinet, glass, stacked and niche uppers it stops at the upper bottom as today; behind a hutch it stops at the counter. Windows cut it as they cut uppers.
- New material slot `hood` (kitchen runs only; "Hood and shelves"): the chimney hood body and floating shelves. Default: the box material.

**Geometry** (`kitchen_run_geometry.js`, real geometry at every tier, merged per level per slot):
- Chimney hood: a flared canopy from 30 in above the counter (66 in), element width plus 3 in each side, 21 in deep at the bottom, 12 in tall; a 2 in mantel band on top of it; then a tapered chimney to the ceiling, 60% of the canopy width, 12 in deep, ending in a 3 in crown band. A steel liner underside in the appliance slot (one quad). The uppers beside it butt to it.
- Stacked: two door tiers, the door style and hardware per tier (no hardware on the top tier at Low, as Low drops all hardware).
- Hutch: box, door fronts by style, a top and a crown if `style.crown`.
- Niche: box with the open bay (back, sides, bottom shelf), doors above.
- Floating shelf: boards in the `hood` slot.
- Full backsplash in the backsplash slot, cut at windows.
- The `hood` slot adds one draw per level only when a chimney hood or floating shelf exists. No new programs or textures.
- Bake stamp `+kitchen-details-1` only when a settled kitchen uses any of these upper types or `backsplash: "full"`.
- **Cost** on the demo kitchen with a chimney hood, stacked uppers and full backsplash, at High and Low: draws, triangles, programs. Pin the existing kitchen fingerprints: output is unchanged with none of the new fields.

**Card** (`run_shelf.js`): the new upper types in the element upper list (labels: Stacked to ceiling, Chimney hood, Hutch, Niche, Floating shelves), Backsplash (To uppers / Full height) under Style, and the Hood slot. Argyle: the `add_run`/`update_run` prompt line names the new upper types and `backsplash`.

**Demo:** the demo kitchen's range wall gets a chimney hood, stacked uppers either side and a full backsplash; one run end gets floating shelves. Shot `twin-kitchen` recaptured, plus a close-up shot `twin-kitchen-hood`.

**Tests first:** `test_twin_runs_contract.py` (each upper type allowed and refused, `backsplash` canonical form and refusals, niche width, stacked ceiling fit), `test_twin_runs_ops.py` (update to each), `test_twin_run_geometry_js.py` (fingerprints unchanged at defaults; parts for each type; full backsplash round the hood and cut at a window; hood slot draw only when used; Low), `test_twin_runs_editor_js.py` (the new options and field), `test_twin_gutter_geometry_js.py` (stamp), `test_house_tool.py`, `test_twin_edit_parity_js.py`.

### Task 24: live run drag and open uppers range (5b, owner feedback 2026-12-17)

- **Live drag.** Today a slide handle or gizmo move on a run calls `previewRun`, which runs a full scoped `settle` per frame, so the run lags and jumps. Instead, on gesture start build the dragged run alone into a temporary group (same `kitchen_run_geometry.js` builders, same materials, nothing new compiled) and hide that run's ranges in the merged slot batches (the visibility path runs already use). Each frame only transforms the group: translate along the face line for wall runs, translate and rotate for islands. The card's fit list updates live from `runFit` on the previewed plan (cheap, no geometry). Release or cancel: drop the group, unhide, one settle. Report the drag frame time on the demo kitchen (target under 4 ms per frame, no new programs).
- **Uppers range.** `uppers.bottom_in` opens to 24-120 and `uppers.height_in` to 6-96 (both mirrors, card, Argyle line); the room ceiling is the only real limit and is already a `ceiling` fit issue. Canonical defaults unchanged.
- **Built-in depth.** Built-in elements take `depth_in` 6-36 (default the type's depth, dropped in canonical) and `upper.depth_in` 6-24 (default 12, lockers 15). Fit, corner butt, fill, filler and geometry read it. The card gets Depth (in) per element row with the default as placeholder, and Upper depth. Kitchens and islands refuse both (both mirrors). Geometry test: depth drawn; built-in fingerprints unchanged at defaults.
- Tests: `test_twin_runs_editor_js.py` (drag builds one temporary group, transforms it without a settle per frame, one settle on release, cancel restores), `test_twin_runs_contract.py` (new ranges), `test_twin_runs_ops.py`.

### Task 27: backsplash per element and models on every fixture (5b, owner feedback 2026-12-17)

- **Backsplash per element:** element field `backsplash: "full"` (else the run's setting) runs that column's backsplash to the ceiling, behind any upper that is not a cabinet box (`none`, `shelf`, `floating_shelf`, `hood`, `chimney_hood`); a canopy `hood` floats in front of it. The run's `full` also covers `hood` columns. Card: a Backsplash choice per element row (Run setting / Full height).
- **Models on every appliance and fixture:** `model` allowed on `cooktop` and `sink` (replaces the basin) as well; a new procedural faucet on every sink (High and Low, appliance slot) with its own `faucet_model`; `upper.model` on `hood` and `chimney_hood`. Each fitted to its box like the existing appliance fit. 5c's new appliances take `model` from the start.
- **Sink style (owner 2026-12-17):** sink element field `style`: `undermount` (default, dropped in canonical), `apron`, `drop_in`, in both mirrors.
  - `undermount` (today): counter cut 3 in inside the column on all sides, bowl below, false front on the sink base.
  - `apron` (farmhouse): with `l = a + 1.5 in`, `r = b - 1.5 in` (column a..b), the counter cut is `[l, r] x [3 in, cd]` (cd = counter front, today 25.5 in), so no counter strip remains in front of the bowl. The bowl's side walls sit at `l` and `r`, its back at 3 in, its floor 10 in below `ct`. The apron face is the box `[l, r] x [ct - 10 in, ct] x [cd - 0.75 in, cd]`: its front is flush with the counter's front edge, so the side counter strips end flush with it, with no step. The sink base's false front and cap rail go; its doors run from the toe kick to `ct - 10 in`. A column under 30 in is a fit issue. Allowed on wall runs and island fronts; refused on an island back row.
  - `drop_in`: the undermount cut plus a rim box 1 in wide around the cut, from `ct` to `ct + 0.25 in`.
  - Slots: the bowl, apron face and rim all go in the `appliance` slot. 0 new draws and 0 new programs for every style. All three draw at High and Low.
  - Model fit box (front flush, see models below): undermount = the cut rect from `ct - 8 in` to `ct`; drop-in = the cut rect plus the rim, from `ct - 8 in` to `ct + 0.25 in`; apron = `[l, r] x [ct - 10 in, ct] x [3 in, cd]`, including the face. A sink `model` replaces the bowl, the rim and the apron face; the counter cut and the base still follow `style`.
  - Mirror texts (both mirrors, identical): `style` on a non-sink: "Only a sink takes a sink style."; apron on an island back row: "An apron sink goes on the front of an island."; fit issue `{kind: 'sink', element}` with the message "An apron sink needs a sink base 30 in wide or more."
  - Card: Sink style on the sink row (Undermount / Apron front / Drop-in).
- **Over-the-range microwave (owner 2026-12-17):** a new upper type `microwave`, allowed only on `range` and `cooktop` columns in kitchens. Islands and built-ins refuse it: "An over-the-range microwave goes over a range or cooktop on a wall run." Any other kitchen column refuses it: "An over-the-range microwave goes over a range or cooktop." Both texts identical in both mirrors. It is set in both mirrors and is a Card upper choice "Microwave, cabinet above".
  - **Microwave:** a box the column width wide, `height_in` 14-20 (default 17), 15.5 in deep from the wall. Its bottom is the run's upper bottom line (`upperBottom`), so it lines up with the neighbouring uppers. It is drawn in the `appliance` slot. A `dark` glass door panel covers the left 70% of its front and an `appliance` control strip the rest.
  - **Depth:** the microwave refuses `upper.depth_in`: "An over-the-range microwave is 15.5 in deep."
  - **Cabinet above:** a cabinet at the run's upper depth (12 in by default; the run setting, not a per-element depth) from the microwave top to the uppers' top line (bottom + height), with a door split like other uppers.
  - **Fields:** `upper {type: 'microwave', height_in?, model?}`. The `upper.model` replaces the microwave box only, with a front-flush fit to the microwave's own front plane (15.5 in from the wall), not the base door plane.
  - **Fit issues** (kind `microwave`), both mirrors, with identical messages:
    - microwave top below 66 in: "An over-the-range microwave needs its top 66 in or more above the floor.";
    - the cabinet above is under 10 in: "The cabinet over the microwave is under 10 in. Raise the uppers or shorten the microwave.";
    - the column is not 30 in wide: "Over-the-range microwaves are 30 in wide."
    - Red: low top and width issues turn the microwave box red; the short-cabinet issue turns the cabinet above red.
  - **Window over the column:** the microwave and the cabinet above are one upper column, so the existing upper-over-window rule applies to both unchanged (same fit issue and red as a cabinet upper there).
  - **Low tier:** identical boxes at Low (the glass panel and control strip are plain boxes, about 24 tris). Draws: a range column always brings `appliance` and `dark`, so 0 new draws there; over a cooktop on a level with no range, sink or dishwasher the `appliance` slot can be new (+1 draw), pin that case.
  - **Cost and tests:** a full backsplash runs behind it. Draws at High and Low; 0 new draws, 0 new programs. Tests: contract, ops, geometry (box at the bottom line, cabinet above, each fit issue, model fit), editor, and a parity case for an upper-type edit to `microwave`.
- **Model fit is front-flush (owner question 2026-12-17):** every appliance and fixture model is scaled uniformly into its box as today, but placed with its front face at the box's front plane (door plane for appliances, counter front for an apron sink), not centred in depth. A counter-depth fridge model then reads flush with the doors. Existing model fits update; pin a test per type.
- Tests: contract, ops, geometry (faucet parts, each model fit incl. front-flush, per-element backsplash, each sink style at High and Low: apron has no counter in front of the bowl, apron face flush with the counter front, doors stop below the apron, drop-in rim, under-30 in fit issue), editor, a parity case for a sink style edit.

### Task 26: land 5b

Caps entry, version bump (check main's `config.yaml`), the manager's look check (overview, kitchen focus, hood close-up at High and Low), final review, `land --piece "Kitchen uppers and hoods"`.

### Task 25: kitchen appliances and storage (5c)

Islands take `rangetop`, `style: "apron"` sinks, `beverage_fridge`, `appliance_bay`, fluted fillers and `forward_in`. `wine_column` is tall, so islands refuse it with the existing tall-element text. Built-ins refuse all of it. Names below are `ct` = counter top (36 in), `cd` = counter front (25.5 in), `baseTop` = counter underside, `depth` = base depth, all as the geometry uses them today. Every new appliance takes `model` (Library model, front-flush fit as task 27).

- **`rangetop`** (Rangetop, 24-48, 36): uppers as range/cooktop (default `hood`; `chimney_hood`, `microwave` allowed). Geometry: a base with two equal drawers (doors slot, drawer pulls) from the toe kick to `ct - 6 in`; a stainless unit (`appliance`) `[a,b] x [ct - 6 in, ct + 1 in] x [0, cd]`, front flush with the counter front; grates (`dark`) `[a + 1, b - 1] x [ct + 1, ct + 1.75] x [2, cd - 1]`; knobs (`dark`, High only) `max(4, round(width_in / 6))` boxes 1.5 x 1.5 x 1 in, evenly spaced, centred at `ct - 3.25 in`, on the unit front. The counter does not run over it (cut like a range). Model fit box: `[a,b] x [ct - 6, ct + 1.75] x [0, cd]`; the model replaces unit, grates and knobs; the drawers stay.
- **`forward_in`** (element field, 0-3, default 0, dropped in canonical; kitchens and island fronts): the element's carcass, toe kick, fronts, appliance and the counter over it come forward by `forward_in`; the back stays at the wall. Where neighbouring counter fronts differ, the counter steps with a return face (counter slot). Uppers do not move. A model's front plane moves with it. Islands: front row only; the island's fit footprint grows by the largest front `forward_in`. Refusals (both mirrors, identical): out of range "Choose a pull-forward from 0 to 3 in."; on a built-in "Pull-forward is for kitchens and islands."; on an island back row "Pull-forward is for the front of an island."
- **Fluted filler**: filler `variants: ['plain', 'fluted']` (plain dropped in canonical), kitchens and islands. Fluted at High: `n = max(2, floor((width_in - 0.25) / 0.75))` flutes, each 0.5 in wide and 0.25 in proud of the filler face, evenly spaced, the filler's full front height (doors slot). Low: the plain board.
- **`sink` material slot** (kitchens and islands, card label "Sink"): the bowl, apron face and rim move from `appliance` to `sink`; the faucet stays in `appliance`. Unset default: white ceramic (a flat colour, roughness about 0.25, no texture) for apron sinks, the appliance stainless for the others. Cost: +1 draw per distinct sink finish on a level that has a sink (so +1 for the usual kitchen); pinned. Add `sink` to the bake key role map with a test.
- **`beverage_fridge`** (Beverage fridge, 15-24, 24; default upper `cabinet`): under-counter like the dishwasher, floor to `baseTop`; stainless frame (`appliance`) 1.5 in wide round a glass door (`glass` pane over a `dark` interior box 1 in behind it), a vertical bar handle (`hardware`, High only) on the side away from the run's nearest wall end. Counter runs over it. Model fit box `[a,b] x [0, baseTop] x [0, depth]`.
- **`wine_column`** (Wine column, tall, 18-48, 24; variants `single`, `double`): a stainless unit from the floor to `min(84 in, upper top line)`, panelled door frame as the beverage fridge, glass over a dark interior; at High, horizontal rack lines every 6 in behind the glass (`box` slot, 0.5 in thick). `double` = two glass doors side by side; a double under 36 in is a refusal "Choose a double Wine column width of at least 36 in." Above the unit, if the upper top line is higher, a cabinet with doors to the top line (as the oven tower), crown when `style.crown`. Model fit box: the unit box.
- **`appliance_bay`** (Appliance bay, 18-36, 24; default upper `cabinet`): carcass sides, back and bottom (`box`); a 6 in drawer front under the counter (doors, pull); below it an open bay; on the bay floor two pull-out bins side by side, each `(inner width - 0.5) / 2` wide, 9 in high, 20 in deep, front 0.5 in behind the face. High: each bin is an open box (sides, front, back, bottom, 0.5 in walls, `doors` slot). Low: each bin a solid box.
- **Fridge `alcove`** (element bool, default false, dropped; fridge only): a bridge cabinet over the fridge from the fridge top (70 in) to the upper top line, 24 in deep, doors split in two when over 24 in wide, crown when `style.crown`. It replaces the fridge's upper. Refusals: "Only a fridge takes an alcove."; on the panelled variant "A panelled fridge is already built in."; an alcove fridge with a non-default upper "A fridge alcove has its own bridge cabinet." (task 33 puts it between the side panels).
- **Bake stamp** `+kitchen-appliances-1` only when a settled kitchen or island uses any of the above (rangetop, forward_in, fluted filler, beverage_fridge, wine_column, appliance_bay, alcove) or an apron sink.
- **Card** (`run_shelf.js`): the new types in the element add list; Pull-forward (in) on each row (placeholder 0); variant choices Plain/Fluted and Single/Double; an Alcove checkbox on fridge rows; the Sink slot. **Argyle**: the `add_run`/`update_run` line names the new types, `forward_in`, `alcove` and the variants.
- **Demo**: a separate scene (pinned scenes unchanged): a kitchen wall with a rangetop pull-forward group (`forward_in: 2`) flanked by fluted fillers under a chimney hood, a beverage fridge, a wine column, an appliance bay, a fridge with alcove, and an apron sink; shot `twin-kitchen-appliances`.
- **Cost**: the new scene at High and Low (draws, tris, programs); 0 new programs, no new textures. Existing pins move only by the `sink` slot draw; name each.
- **Tests first**: contract (each type, range, variant, canonical drop, every refusal, identical in both mirrors), ops, geometry (each type at High and Low, rangetop cut, pull-forward counter step, fluted count, sink slot and default finish, alcove bridge, each model fit box), editor (each control saves the right record), parity cases for a rangetop add and a `forward_in` edit, the bake stamp, cost pins.

### Task 33: appliance side panels and drag follow-ups (5c)

**Drag follow-ups (5b re-review).** In `run_drag.js`: S1, a Library model that loads while the pointer is still ghosts at the old spot: in `onChildAdded`, queue one `queueMicrotask` re-mask (single-queue guard, a `disposed` flag so a disposed drag does nothing); test that the settle happens without calling `update()`. S2: the drag group keeps the placeholder after a late load: re-run `copyModels` on the dirty path. N1: no double `setMask` on a frame that falls back to the transform path. N3/N4: `withDragModels` deletes its manifest entry in `finally` and builds the gated manifest object explicitly. Row labels read "Element N backsplash", "Element N sink style", "Element N microwave height" (lower case after the number).

**Appliance side panels (owner 2026-12-17).** Every appliance gets a finished panel on each side: full height on a fridge, to the counter on the others, none on a range.

Owner: every appliance gets a finished panel on each side. Fridge panels go full height like the oven tower; the others go to the counter. A range has none (it rises past the counter).

- Record (both mirrors): element `panels` "both"|"left"|"right"|"none" (both); canonical drops it at "both". Allowed on dishwasher, fridge `bare`, beverage_fridge, wine_column, laundry. Refused on range: "A range has no side panels." Not on the panelled fridge (it is already a cabinet with gables), oven tower, pantry or ordinary bases.
- Geometry: 0.75 in panels INSIDE the element width (the record's widths and fit sums do not change; the appliance or its model fits between the panels, so a 24 in dishwasher element draws a 22.5 in machine). Doors slot (door finish), real at High and Low.
  - Under-counter (dishwasher, beverage_fridge, laundry side_by_side): floor to the counter underside, run depth; the counter runs over them.
  - Tall (fridge bare, wine_column, laundry stacked): floor to the run's tall top with the crown, like the oven tower. Depth = max(run depth, appliance depth): 30 in beside a bare fridge, so the panel covers the fridge side.
  - Islands: dishwasher and beverage_fridge in an island get them too.
- Fridge `alcove` (task 25): the bridge cabinet narrows to fit between the panels, which run to the upper top line on an alcove fridge.
- A rangetop sits on drawers, so it takes no panels: "A rangetop sits on its drawers; it has no side panels." (both mirrors).
- Models: the front-flush fit (task 27) uses the width between the panels.
- Card: "Side panels: Both / Left / Right / None" on those elements.
- Existing records change look on purpose (panels default on): re-pin the cost and fingerprints that move, name them in the report.
- Cost: 0 new draws, 0 new programs, about 12 tris per panel at High.
- Tests: contract both mirrors (default, canonical drop, refusal on range, each allowed type), geometry (panel heights under-counter vs tall, fridge panel depth 30, appliance width narrows 1.5 in, island dishwasher, none/left/right), editor control, parity case, cost pin.

### Task 32: island or table (5c, owner feedback 2026-12-17; replaces the L-extension and the open element)

Owner: a top-level Island | Table selector on islands. Table gives just size and materials. The `extension.out_in/width_in/seating` record change and the `open` element are both DROPPED (the 5a straight extension stays).

- Record (both mirrors): island field `form` "island"|"table" (island; dropped in canonical). With `form: "table"` the record is `{host {floor}, at, rotation, form: "table", length_in 24-192 (72), width_in 18-60 (36), height_in 28-44 (36), legs "corner"|"inset" (corner), materials {top, base}}`. Table refuses `elements`, `faces`, `seating`, `ends`, `back`, uppers and appliances: "A table has no cabinets. Switch it to Island to add them." Switching form keeps the island's fields in the editor session but the saved record holds only the active form's fields.
- Geometry: top `length_in x width_in`, 1.5 in thick, counter slot, top surface at `height_in`. Legs 3.5 in square, base slot (box finish): `corner` puts them flush at the 4 corners, `inset` 3 in in from each edge. A 4 in x 0.75 in apron between the legs, 0.5 in in from the top's edge on the leg line. No toe kick, no doors. High and Low identical.
- Fit: room and overlap as islands; a table may BUTT a wall run's counter (shared edge, no gap) without an `overlap` refusal, so it can meet the counter as a peninsula; intersecting by more than 0.25 in is still refused. Walkway 36 in: card hint, as islands.
- Card: a segmented "Island | Table" at the top of the island card. Table shows Length, Width, Height (with presets Table 30 / Counter 36 / Bar 42), Legs (Corners / Inset), Top and Base materials. Handles: end handle sets length, side handle sets width; the run drag (task 24) moves it.
- Add menu: "Table" next to "Island" creates `form: "table"` at the defaults.
- Cost: 0 new draws, 0 new programs; about 70 tris.
- Tests: contract (form, ranges, refusals, canonical both mirrors), ops, geometry (top, legs corner/inset, aprons, High and Low), fit (butting allowed, intersecting refused), editor (toggle, presets, handles), parity case, cost pin. Demo: a table butting the demo kitchen run as a peninsula; shot it.

### Task 31: island back row and ends (5c, owner feedback 2026-12-17)

## Record changes (both mirrors: kitchen_runs.js, twin_runs.py)

- `back_depth_in` 9-24 (24), only with `faces: "both"`; dropped in canonical at 24 or when one-sided. Back row = shallow doors at that depth; box depth = 24 + back_depth_in.
- BACK ROW LAYOUT (owner 2026-12-17: today it mirrors the front and puts a panel behind appliances; wrong). The back row no longer follows the front at all.
  - Default `back.layout: "even"`: the back box length is split into n equal bays, n = ceil(length / 36 in); each bay is a pair of doors when the bay is over 24 in wide, else one door. All doors in the row are the same size. No panels behind appliances.
  - Optional `back.elements` [...] (the back row's own element list, base-type only: `base` with doors/drawers, `shelves`, `filler`), laid out like a front row; its widths must sum to the box length (fit `overrun`/`underfill` as wall runs). Setting it switches layout to "custom"; clearing it returns to even.
  - Record shape becomes `back {depth_in 9-24 (24), elements [...]|absent}`; `back` dropped in canonical when one-sided or at defaults. (Replaces `back_depth_in` below.)
  - Card: Back side section (when Faces = both): Depth, "Even doors" / "Set my own" toggle, element rows like the front when custom.
- Seating `back` with `faces: "both"` is now allowed: the counter overhangs the back row by `overhang_in`. Remove the refusal "Seating on the back needs a one-sided island." Card hint (not red) when seating back, both faces, overhang < 12 in: "Under 12 in of knee room."
- `ends.left|right` gain values: `panel` (box depth, as today), `full_panel` (doors slot, floor to counter underside, covering the whole counter depth including front and seating overhangs), `waterfall` (unchanged, already full depth), `legs` (CHANGED: legs stand at the counter's corners on that end, so a seating overhang on the back gets its leg at the overhang corner; apron between; the end still overhangs 5 in), `cabinet` (shallow end cabinet opening to the side: doors, spans the full counter depth under the counter, depth `ends.depth_in`), `shelves` (same box, open shelves, 2 shelves), `none`.
- `ends.depth_in` 9-18 (12), shared by `cabinet` and `shelves`; dropped in canonical at 12 or when neither end uses it. The island's length grows by it on that end; counter covers it plus 1.5 in.
- Refusal carried from task 27: a sink with `style: "apron"` in `back.elements`: "An apron sink goes on the front of an island." (both mirrors, identical; back rows are base-type only, so refuse it in that validation path).
- Refusals: `cabinet`/`shelves` on the end that is the seating side ("Seating on the left needs legs, a panel or nothing on that end.").

## Geometry, fit, card, tests

- Geometry: back row at back_depth_in; full_panel; legs at counter corners; end cabinet/shelves with doors slot faces, box slot carcass; counter footprint grows. No new draws or programs (same slots).
- Fit (room, overlap, walkway) uses the grown counter footprint; footprint helper shared.
- Card: Back depth (in) when Faces = both; Ends list with the new values; End depth (in) when an end is cabinet or shelves.
- Tests: run contract both mirrors (canonical drop, ranges, refusals, seating back + both allowed), geometry (back depth drawn, full_panel covers overhang, legs at overhang corner, end cabinet/shelves, existing island fingerprints unchanged except legs-with-back-seating which moves on purpose), edit parity cases, cost pin.
- Demo: second island in twin-island with shallow back + seating + cabinet end + full_panel end; shot it.

### Task 34: stacked uppers over tall elements; glass per tier (5c, owner feedback 2026-12-17)

Owner: stacked cabinets go over a fridge but not over an oven tower; one set by the fridge has glass doors while every other stacked set is solid.

- Record (both mirrors):
  - `oven_tower`, `pantry` and `wine_column` take `upper: {type: "stacked"}`; their uppers list becomes `["none", "stacked"]`.
  - `upper.glass` takes `"solid"`, `"lower"`, `"top"` or `"both"` and is allowed only on `stacked`. Absent inherits `style.door` (both tiers glass on a glass-styled run, otherwise solid); `solid` forces the run's solid style (shaker on a glass-styled run). `lower` is refused on the oven tower, pantry and wine column, whose stacked upper is only a topper (a bare fridge keeps it: its over-fridge cabinet is the lower tier). Built-in full-height lowers do not take stacked uppers. Refusals: "Glass doors are for stacked uppers; use the Glass upper for a single cabinet.", "Choose solid, lower, top or both for stacked glass doors.", "Glass lower needs an upper cabinet below the stacked top; tall elements only take solid, top or both."
- Geometry:
  - A tall element with stacked: the body ends at the run's stacked split line (`stackedSplit(uppers bottom, ceilingTop)`). A topper cabinet with its own doors fills from the split to `ceilingTop` at tall depth, and the crown goes on top. The rows line up with the neighbouring stacked tiers.
  - `glass` uses the existing glass door path, per tier: `lower` puts glass on the lower tier only, `top` on the upper tier only, `both` on both tiers. It applies to the tall topper too.
  - Low: flat fronts with no pulls. A glass tier at Low is a flat glass-slot panel.
- Fit: the same `ceiling` issue as stacked.
- Card:
  - "Doors: Solid / Glass lower / Glass top / Glass both" on stacked uppers; the oven tower, pantry and wine column keep "Solid / Glass top / Glass both".
  - Stacked appears in the tall elements' upper list.
- Argyle text: name both.
- Bake marker: `+stacked-tall-glass-1`, only when used.
- Cost: 0 new programs. The glass slot adds 1 draw only on a level that had no glass.
- Also carry the task 33 re-review nits:
  - stacked laundry crown only when its bridge or both panels are drawn;
  - tighten the box-slot test for stacked laundry (gables only at 81 in and above);
  - the crown-support test includes the bridge gables;
  - the bare-fridge bridge depth vs the 30 in panel crown with one panel.
- Tests:
  - contract both mirrors;
  - geometry: split line matches the neighbour, topper reaches `ceilingTop`, glass tiers at High and Low;
  - editor control;
  - parity case;
  - cost pin.

### Task 35: kitchen run ceiling height (5c, owner report 2026-12-17; cause under investigation)

Owner: two stacked runs on inside walls of the same 10 ft room. The fridge run reaches the ceiling. The main run's stacked uppers and hood stop a few inches below it, and a tall element raised past that line draws red. `runTop` reads that run's ceiling low. The suspect is a roof section's underside (roof thickness is 3 in) over the run, which the drawn ceiling does not follow. Diagnose on the owner's export before briefing. Then the rule is: `runTop` matches the drawn ceiling everywhere.

### Task 28: land 5c

As task 26, `land --piece "Kitchen appliances and storage"`.

(The build page holds at most 20 tasks, so the landed pieces show only their landing tasks.)

# Plan: piece 7a, vanities, mirrors and lights

Design: "Piece 7: bathrooms". All three tasks are Codex. Precedent: the built-in (`kind: "built_in"`) is a wall run with its own types, presets and slots, so the bath run follows the built-in path everywhere a kind branches (`kitchen_runs.js` + `services/twin_runs.py` mirrors, `kitchen_run_geometry.js`, `run_shelf.js`, `draw.js`, `cards.js`, `dock.js`, `scene_tools.js`, `icons.js`). Kitchen, built-in and island fingerprints, cost pins and bake keys stay byte-identical.

## Shared record for 7a (both mirrors)

```
{id, kind "bath", host {wall, side}, at, fill (false),
 counter_in 30-38 (34), depth_in 16-24 (21),
 uppers {bottom_in 36-60 (40), top_in 66-96 (84)},
 elements [{type, width_in, variant?, sinks?, upper {type, ...}, model?, faucet_model?}],
 style {door, hardware, toe_kick},
 materials {box, doors, counter, hardware, fixture, mirror}}
```

- Canonical drops `counter_in` 34, `depth_in` 21, `uppers` at defaults, `fill` false, `sinks` 1, variants at their first value, `upper` at the type's default. `style.face_frame` and `crown` refused on bath ("Face frames and crown are for built-ins and kitchens.").
- **Types** (width range, default; variants, first is default):
  - `vanity` Vanity (18-72, 36; `doors`, `drawers`, `open`, `floating`), `sinks` 1|2, 2 needs 60 in or more: "Choose a double vanity width of at least 60 in."; default upper `mirror`.
  - `vessel_vanity` Vessel vanity (18-72, 30; same variants), `sinks` 1|2 as vanity; default upper `mirror`.
  - `drawers` Drawers (12-36, 18): three equal drawers; default upper `none`.
  - `tower` Linen tower (12-24, 18; `counter`, `floor`): `counter` sits on the counter from counter top to `uppers.top_in`; `floor` stands from the floor to `uppers.top_in` at run depth and the counter stops at it. Doors, two shelves inside not drawn. Uppers `none` only.
  - `knee` Makeup knee (24-48, 30): counter over, one 4 in drawer under it, open knee space below, no toe kick; default upper `mirror`.
  - `filler` Filler (1-6, 3).
  - `sinks`, `faucet_model` and `model` (the basin) only on the two vanity types: "Only a vanity takes a sink." `toilet`, `tub`, `shower` are 7b: refuse them now with "Choose a vanity, vessel vanity, drawers, tower, knee or filler."
- **Uppers** (`upper.type`): `mirror` {`frame` "frameless"|"framed", `width_in` 12-72 (element width - 4, at most 68), `height_in` 18-48 (36), `model`?}; `medicine` {`mount` "surface"|"recessed", `width_in` 12-36 (min(element width - 4, 24)), `height_in` 20-36 (26)}; `shelf` (one floating shelf); `none`. A mirror or medicine wider than its element: "A mirror cannot be wider than its element." `lights` is task 37's (record shape there; refuse it until then is not needed: task 37 adds it).
- **Presets** (`add_run` with `kind: "bath", preset`): `single_vanity` (vanity 36 + mirror), `double_vanity` (vanity 72, sinks 2, mirror 68 wide), `vanity_tower` (vanity 48 + mirror, tower 18 `counter`). Unknown: "Choose single_vanity, double_vanity or vanity_tower." (7b adds its four.)
- **Fit**: wall end, door, window, run, corner as built-ins (a mirror, medicine cabinet, shelf or counter tower over a window is red as kitchen uppers are). Card-only warning: 21 in clear in front of each vanity and knee to the nearest wall, run, island or fireplace ("Under 21 in of space in front of the vanity."), kind `clearance`, never red.
- **Ops/Argyle**: `add_run`/`update_run`/`delete_run` take the kind; the Argyle `add_run` line names `kind: "bath"`, the presets, the types and the uppers.

## Task 36: bath run record, fit, ops, geometry, bake, demo (7a)

- Contract above, both mirrors identical (every refusal string, canonical, presets).
- Geometry (new `bath_parts.js` called from `kitchen_run_geometry.js` for `kind: "bath"`; kitchens untouched). `ct = counter_in`, counter 1.5 in thick (`counter` slot) at depth `depth_in + 1` in; toe kick 4 x 3 in when `style.toe_kick` (not under floating or knee); a 4 in backsplash on the wall along the counter (`counter` slot).
  - Vanity `doors`: two doors over 24 in wide, else one; `drawers`: three drawers; `open`: carcass with one shelf 8 in above the floor; `floating`: carcass from 12 in above the floor to the counter underside, no toe kick.
  - Undermount basin (`fixture` slot): an oval bowl 17 x 13 in, 6 in deep, centred at depth `depth_in/2 + 1`, cut into the counter (as the kitchen sink cut); two basins centred at 1/4 and 3/4 of the width when `sinks` 2. High: 16-segment oval; Low: a rectangular cut and box bowl.
  - Vessel basin (`fixture`): a 16 in round bowl, 5 in high, on the counter; the counter is not cut. High 16 segments; Low an 8-sided prism.
  - Faucet (`hardware` slot, not appliance): the kitchen faucet builder scaled to a 6 in spout behind each basin; a tall 12 in faucet for vessel basins. Low: one box.
  - Mirror (`mirror` slot): a 0.25 in plane on the wall, centred over its element, bottom at `uppers.bottom_in`; `framed` adds a 1.5 in frame (`hardware` slot, 0.75 in proud). Medicine: `surface` = a 4.5 in deep box (`box` slot) with a mirror door face; `recessed` = mirror face 0.5 in proud with a 0.75 in frame. Shelf: 1.5 in thick, 8 in deep, element width, at `bottom_in + 18 in` (`box` slot).
  - Models: `model` replaces the basin (fit box: bowl box, front-flush rules as task 27), `faucet_model` the faucet, `upper.model` the mirror plane (fit box: mirror box).
  - Slots: `fixture` white vitreous china (flat colour, roughness 0.2, no texture), `mirror` (metalness 1, roughness 0.03, near-white; task 38 adds its probe). Each adds a draw only on a level that uses it. 0 new programs beyond these two materials' first compile; no textures.
  - Low: flat fronts, no hardware, simpler basins (above).
- Bake: `+bath-1` in the stamp list only when a settled bath run exists; role map entries for `fixture` and `mirror`.
- Demo: a separate scene (pinned scenes unchanged), an invented bathroom: a double vanity with framed mirrors, a counter tower, a floating vessel vanity on the next wall with a medicine cabinet; shot `twin-bath-vanities`.
- Cost: the new scene at High and Low (draws, tris, programs), and the kitchen pins unchanged.
- Tests first: contract both mirrors (each type, range, variant, canonical drop, every refusal, presets), ops, fit (window, clearance warning), geometry (each type at High and Low, basin cut, double basins, vessel uncut, floating, mirror placement, frame, medicine both mounts, model fit boxes), slots only when used, kitchen/built-in/island fingerprints unchanged, bake stamp, scene parity, edit parity cases (add preset, update element), cost pin.

## Task 37: Bathroom tool, card and mirror lights (7a)

- **Tool**: `add-bath` "Bathroom" in the More structure menu (icon in `icons.js`): click a wall face inside a room, then pick a preset (as built-in presets); hint "Click a wall inside a room where the bathroom goes." Labels "Bathroom" in cards, dock crumbs, delete dialog ("Delete this bathroom?", "Undo restores the bathroom."), scene row "Bathroom".
- **Card** (`run_shelf.js`): Counter height, Depth, Uppers bottom/top; element rows with the bath types, variants, Sinks 1/2 on vanities, upper type, mirror Frame/Width/Height, medicine Mount/Width/Height; basin, faucet and mirror model pickers; materials Box, Doors, Counter, Hardware, Fixture, Mirror; the clearance warning in the issues list; the cost line as runs.
- **Lights** on a mirror (record, both mirrors): `upper.lights {style "sconces"|"bar"|"pendants", entity, ids [fixture ids]}`.
  - Card: "Add lights: Sconces / Bar / Pendants", then the light it belongs to: a list of the house's `light.*` entities (this room's lights first), or a typed entity id (default `light.<room slug>_vanity`). Fixtures are entity-owned today; with no Home Assistant link they are stored, drawn and baked, and they shine when that entity exists and is on (the existing fixture behaviour; no new HA dependency).
  - Saves one batch: `add_light_fixture` ops at the mirror + `update_run` writing `upper.lights`. Sconces: two `point` fixtures 4 in outside the mirror's side edges at its centre height, 4 in off the wall. Bar: one `line` fixture across the mirror top (mirror width - 4 in), 3 in above it, facing out. Pendants: two `point` fixtures 6 in outside the side edges, 6 in below the mirror top, 8 in off the wall. Each uses `anchor {kind: "wall", ...}` as wall-placed fixtures do so they follow the wall; they do not follow a later run slide (card note: "Lights stay where placed; Re-place lights moves them to the mirror."), with a **Re-place lights** button that updates their positions.
  - "Remove lights" deletes the fixtures and clears `upper.lights`.
  - Deleting a bath run whose mirrors have lights asks "Keep its lights?" with Keep and Delete (in-app dialog, never a browser dialog); Delete removes the fixtures in the same undo batch.
  - Refusals: `lights` on a non-mirror upper "Lights go on a mirror."; bad style "Choose sconces, bar or pendants for the lights.".
- Argyle line: names `upper.lights`.
- Tests first: editor (tool, preset pick, every control saves the right record, lights add/re-place/remove, delete keep/delete), contract both mirrors for `lights`, edit parity cases (add lights batch, delete with lights), scene rows.

## Task 38: mirror reflections (7a)

- `reflection_probes.js`: a new binding kind `mirror`. Each room that holds a settled bath mirror gets one box-projected cube probe: box = the room's floor polygon bounds from its floor to its ceiling, centre at the mirror run's room centre at 5 ft; captured with the bake and on the existing lamp/sky refresh rules, excluding the mirror surfaces themselves (`excluded` already drops reflection materials).
- The `mirror` slot material binds with `reflectionMaterial(material, 'mirror', roomId)`; probe size 128 at High, 64 at Medium; Low: no probe, the scene environment only (as `enabled = tier !== 'low'`).
- Texture units: one `samplerCube` per mirror material program; measure units on the demo at High and Medium against the 16-unit budget and report them. No new unit when a probe sampler is already bound to that program.
- Cost: capture time per probe, draws/tris unchanged, programs +1 at most.
- Tests first: a mirror binding gets a probe whose box matches the room, Low binds none, capture excludes mirrors, probe count = mirrored rooms, the cost line.
- Demo: `twin-bath-vanities` at High shows the room in the mirror; capture a second angle shot `twin-bath-mirror`.

## Task 39: land 7a

Caps entry, version bump, look check (overview, bathroom focus, mirror close-up, High and Low), final review, `land --piece "Bathroom vanities, mirrors and lights"`.

# Plan: piece 7b, toilets, tubs and showers

Design: "Piece 7: bathrooms". Tasks 40 and 41 are Codex; reviews Claude while Gemini is out. 7a bath runs, kitchen, built-in and island fingerprints, cost pins and bake keys stay byte-identical; `+bath-1` keeps its meaning.

## Shared record for 7b (both mirrors: `kitchen_runs.js`, `services/twin_runs.py`)

- **New bath types** (added to `BATH_TYPES`; width range, default; variants, first is default):
  - `toilet` Toilet (30-36, 30; `floor`, `wall_hung`). Uppers `none` (default), `shelf`, `medicine`. The width is the toilet's clear slot.
  - `tub` Tub (54-72, 60; `alcove`, `drop_in`). Element fields `depth_in` 30-32 (30), `shower` `"none"|"head"|"glass"` (`none`): `head` adds a valve and head, `glass` adds those plus a fixed glass panel on the half of the front nearest the head. Uppers `none` only.
  - `shower` Shower (32-72, 48; `alcove`, `walk_in`). Element fields `depth_in` 32-60 (36), `glass_side` `"left"|"right"` (`left`, which side the fixed panel of a walk-in sits; the head is on the other side; refused on alcove: "Only a walk-in shower takes a glass side."). Uppers `none` only.
  - Refusals: `depth_in` outside its range "Choose a tub depth from 30 to 32 in." / "Choose a shower depth from 32 to 60 in."; `depth_in` on other types "Only a tub or shower takes a depth."; `shower` on non-tubs "Only a tub takes a shower."; bad value "Choose none, head or glass for the tub shower."; bad `glass_side` "Choose left or right for the glass side.". `sinks` stays vanity-only. `model` is allowed on vanities (basin), toilet (whole toilet), tub (tub body), shower (the head); `faucet_model` on vanities and tubs (the spout): elsewhere "Only a vanity or tub takes a faucet model.". Unknown type: "Choose a vanity, vessel vanity, drawers, tower, knee, toilet, tub, shower or filler."
  - Canonical drops `depth_in` at its type default, `shower` `none`, `glass_side` `left`.
- **Counter and backsplash** stop at toilet, tub and shower elements (each counter run is split as appliances split kitchen counters).
- **Slots:** `BATH_SLOTS` gains `tile` (role `shower_tile`, through `kindMat` like the kitchen backsplash; Library override in `materials.tile`). Glass uses the run module's shared `glass` finish (as kitchen glass doors): no material override, so `materials.glass` is not added (a deliberate narrowing of the design's record: one shared glass, no new program). Each adds a draw only on a level that uses it.
- **Depth:** `runDepth` of a bath run is the largest of `depth_in + 1` and its tub/shower/toilet depths (toilet 28 in floor, 22 in wall-hung); fit and clearance read per-element depth (`bathElementDepth(p, e)`, exported in both mirrors).
- **Bands** (`bathBands`, window fit): toilet `[0, 30]` floor or `[0, 48]` wall-hung (the flush plate); tub alcove `[0, 84]` (tile), drop-in `[0, 34]`; shower `[0, runTop]`. A band over a window is red as today.
- **Presets** (`BATH_PRESETS` adds four): `toilet` (toilet 30), `alcove_tub` (tub 60 alcove), `walk_in_shower` (shower 48 walk_in), `tub_shower` (tub 60 alcove, `shower: "glass"`). Unknown: "Choose single_vanity, double_vanity, vanity_tower, toilet, alcove_tub, walk_in_shower or tub_shower."
- **Clearances** (card-only warnings, kind `clearance`, never red; same obstacle set as the vanity check):
  - toilet front: under 21 in in front: "Under 21 in of space in front of the toilet.";
  - toilet side: along the face, from the toilet centre to the nearest obstacle within its front 21 in strip, or a neighbouring tub/shower/tower/vanity in the run that is deeper than the counter (taller than 34 in), under 15 in: "Under 15 in from the toilet centre to the side.";
  - alcove shower door swing: the door is the drawn door, `min(width - 4, 30, interior - 2)` in wide, where interior is the width inside the side panels or wing walls (one shared helper per mirror, also used by the geometry); under that clear in front: "The shower door needs {n} in to swing open.".
- **Bake:** `+bath-wet-1` in the stamp list only when a settled bath run has a toilet, tub or shower (rooms with only vanities keep their old keys).

## Task 40: toilets, tubs and showers on bath runs (7b)

- Contract above, both mirrors identical (every refusal string, canonical, presets, bands, depths, clearances).
- Geometry in `bath_parts.js` (inches below; wall at z 0):
  - **Toilet floor:** bowl (`fixture`) a lathe ellipse 14 x 19 in footprint, rim 15.5 in, front at 28 in from the wall, seat 1 in on top (`fixture`); tank 20 x 8 x 14 in at 15-29 in against the wall, lid 0.75 in; flush lever (`hardware`). **Wall-hung:** bowl body tapering from 13-14 in deep at the wall to about 8 in at the front, underside 7 in off the floor at the front, rim 15.5 in, front at 22 in, a mounting block to the wall; flush plate 9 x 6 x 0.4 in at 40 in (`hardware`). Centred in the slot. Low: two boxes (bowl, tank or plate). `model`: fit box 20 x 30 x 28 in (wall-hung 20 x 16 x 22), centred, back to the wall.
  - **Tub alcove:** tub body (`fixture`) the slot width minus wing walls by `depth_in`, 15 in high, apron on the front; a rounded inner bowl (High: lathe-like rounded rectangle 12 segments per corner, Low: a box recess). Tile (`tile`) 0.5 in on the wall over the slot from the rim to 84 in; each side of the slot is either against a wall (the run edge within 1 in of the face end): a 0.5 in tile panel the tub's depth, rim to 84 in; or free: a 4.5 in tiled wing wall the tub's depth, floor to 84 in, which the tub shortens by. Spout and valve (`hardware`) on the back wall at the head end (left), spout 4 in over the rim. **Drop-in:** a tiled deck (`tile`) 22 in high over the slot by `depth_in + 4`, the bowl set in it, a 4 in rim of deck all round, tile on the wall 12 in above the deck, no wing walls. `shower: head|glass` on alcove: tile rises to 84 in still; valve at 48 in, head arm at 80 in; `glass` adds a 0.375 in fixed panel (`glass`) on the rim at the front edge from the head end over half the length, up to 84 in, with a 1 in clamp at each end (`hardware`). `shower` on drop-in: "A drop-in tub cannot take a shower." Model: `model` replaces the tub body, `faucet_model` the spout.
  - **Shower alcove:** pan (`tile`) 2 in, curb 4 in high by 4 in wide along the front (`tile`); tile on the back wall from the floor to `runTop`; each side is either against a wall (the run edge within 1 in of the face end): a 0.5 in tile panel the shower's depth, floor to `runTop`; or free (owner 2026-12-18: "tile goes on the sides against walls and glass goes on any freestanding sides"): a 0.375 in fixed glass side panel (`glass`) inside the slot edge, from the back tile face to the shower's depth, from the pan top to the top of the front glass, the pan running under it to the slot edge, with a wall channel at the back and a clamp at the front corner (`hardware`, High only). Showers have no wing walls (tubs keep theirs). All front glass is laid inside the side panels; the door-swing helper's interior uses 0.5 in for a wall side and 0.375 in for a glass side; a hinged door (`glass`, 0.375 in) as wide as the door-swing helper above, at the curb, the rest a fixed panel, both 76 in high from the curb, handle and hinges (`hardware`). **Walk-in:** no curb, pan 0.5 in; a fixed panel on `glass_side` covering the interior front less 24 in, 76 in high; head on the other half. Valve trim 7 in round at 48 in and head (6 in disc on an arm) at 80 in on the back wall (`hardware`), centred on the head half. Linear drain strip at the back wall (`hardware`). `model` replaces the head. Low: flat panels, no handle or clamps, valve and head as boxes.
  - Uppers over a toilet as on vanities (shelf, medicine).
- Cost: the bath demo at High and Low (draws, tris, programs), and the kitchen and 7a bath pins unchanged. Tile and glass add one draw each on a level that uses them; programs: the tile material's first compile only (it is the kitchen backsplash material, so 0 if a kitchen backsplash is already on that level). No textures beyond the tile material's.
- Demo: the bath demo scene (`seed_bath_vanities` in `tools/demo_seed.py`) gains a wet wall on another face of the same room: toilet, alcove tub with `shower: "glass"`, and in a second invented bathroom room a walk-in shower beside a toilet; shot `twin-bath-wet` (and the existing bath shots unchanged). Probe ids unchanged.
- Bake: `+bath-wet-1` stamp; role map entries for `tile` (`shower_tile`) in the run role table and the generator's (`twin_generator.js` ~705).
- Tests first: contract both mirrors (each new type, ranges, variants, every refusal, canonical drops, presets, bands over a window, depth), clearances (toilet front, toilet side, shower door, none when clear), geometry (each type and variant at High and Low, counter and backsplash break at wet elements, wing wall vs wall panel, tub shortened by wing walls, glass panel side, drop-in refuses shower, models fit boxes, tile/glass slots only when used), kitchen/built-in/island/7a-bath fingerprints unchanged, bake stamp present only with wet elements, scene parity, edit parity cases (add `tub_shower` preset, update a shower `glass_side`), cost pin.
- The card (task 37's run card) shows the new types in the element type select, and for them: Variant, Depth, Shower (tubs), Glass side (walk-in showers), the model pickers named Toilet / Tub / Shower head / Spout, and the material row Tile. The Bathroom tool's preset picker lists the four new presets ("Toilet", "Alcove tub", "Walk-in shower", "Tub and shower"). Argyle `add_run` line names the new types, fields and presets. Editor tests cover each new control.

## Task 41: freestanding tub, `kind: "bath_floor"` (7b)

- **Record** (both mirrors): `{id "run:<n>", kind "bath_floor", host {floor: <room id>}, at [x, y], rotation 0-360 (0), elements [{type "freestanding_tub", width_in 54-72 (66), variant "oval"|"slipper" ("oval"), filler "left"|"right"|"none" ("left"), model?, faucet_model?}], materials {fixture, hardware}}`. Exactly one element ("A freestanding tub has one element."); `host.wall`, `fill`, `uppers`, `style` and other run fields refused ("Choose valid freestanding tub settings."). Canonical drops defaults.
- **Frame:** a shared `floorPieceFrame(building, run)` (islands and bath_floor; `islandFrame` stays as an alias so its callers are unchanged), footprint = tub `width_in` x 32 in plus 10 in at the filler end. A helper `floorPiece(r)` (`island` or `bath_floor`) replaces the `kind==='island'` checks in every wall-face consumer (`freeSpans`, `runCorners`, wall-run fit, `faceWindows`, slide handles, `wallFaceLine` users) in both mirrors; island behaviour unchanged.
- **Fit:** `room` and `overlap` as islands (red); no walkway check. Room deletion removes it, as islands.
- **Geometry** (`bath_parts.js` `buildFreestandingTub`): oval: a lathe-style shell 32 in wide, 23 in high, wall 1 in, rounded rim, High 32 segments, equal normal-angle sampling, Low 8 (`fixture`); slipper: the end away from the filler (right when there is none) rises to 30 in. Filler: a floor standpipe 38 in high with a spout arching over the rim, 6 in off the tub end (`hardware`), Low a box post. `model` replaces the tub (fit box width x 32 x 23 in), `faucet_model` the filler.
- **Hand path:** a **Freestanding tub** tool in the More structure menu (icon in `icons.js`): click a room floor; hint "Click a bathroom floor where the tub goes."; it reuses the island move, rotate and live drag handles. Card: Width, Shape (Oval/Slipper), Filler (Left/Right/None), rotation, model pickers Tub and Filler, materials Fixture and Hardware, fit issues, the cost line. Scene row and crumbs "Tub", delete dialog "Delete this tub?" / "Undo restores the tub.".
- **Ops/Argyle:** `add_run` with `kind: "bath_floor"`, `room`, `at` (omitted: room centre); `update_run`/`delete_run` unchanged. Argyle line names it.
- Bake: covered by `+bath-wet-1` (a bath_floor counts). Cost: the demo second bathroom gains a freestanding slipper tub; shot `twin-bath-tub`; pins at High and Low.
- Tests first: contract both mirrors (canonical, every refusal, frame at 0/90/37 degrees, fit room/overlap, floor-piece skips in wall-face consumers, island fingerprints unchanged), ops (add, rotate, room delete removes it), editor (tool, card controls, drag/rotate reuse), scene rows, edit parity (add, rotate), geometry (both shapes High/Low, filler sides and none, model fit box), cost pin.

## Task 42: land 7b

Caps entry, version bump, look check (overview, bathroom focus, tub and shower close-ups, High and Low), final review, `land --piece "Toilets, tubs and showers"`.

# Plan: piece 6, standalone outdoor fireplace

Design: "Piece 6". Task 9 is Codex; review Claude while Gemini is out. Porch, room fireplace, run and fire pit fingerprints, cost pins and bake keys stay byte-identical for houses without an outdoor fireplace.

## Task 9: outdoor fireplace in the yard

- **Record** (`site.fireplaces[]`, a site list beside `fire_pit`; Python `services/twin_yard_fireplaces.py`, JS mirror `static/twin/yard_fireplaces.js`, both reusing the porch fireplace validation and canonical form as `twin_room_fireplaces.py` / `room_fireplaces.js` do):
  `{id "yard_fire:<n>", at [x, y] (site feet, the body centre), rotation 0-360 (0; the firebox faces the rotated +y), width_ft 3-12 (6), depth_ft 2-6 (3), height_ft 4-12 (7, body top above the hearth floor), chimney {height_ft 0-12 (5; 0 = no stack)}, firebox, mantel?, hearth?, band?, model?, fire {switch?, on}, materials {surround, upper, outside, mantel, hearth}}`. `surround_ft` and `placement` are refused ("Choose valid outdoor fireplace settings."); range refusals name the field as porch ones do ("Choose an outdoor fireplace height from 4 to 12 ft.", "Choose a chimney height from 0 to 12 ft."). Canonical drops defaults. No count cap.
- **Geometry** through `buildFireplaceBody` in a new `placement: "freestanding"`: a closed box `width_ft` x `depth_ft` from the ground to `height_ft`; the whole front face (including the stone band and the face around it) `surround`, sides and back `outside`; `upper` paints only the body top, chimney stack and cap; no roof cells, no chase, no wall cut. Firebox, mantel ends (no obstacles, so full overhang), hearth, stone band and full mantel exactly as on a breast fireplace. Chimney stack centred on the body: `max(2, width_ft * 0.5)` wide by `max(1.5, depth_ft - 1)` deep, from the body top up `chimney.height_ft` (`upper`), cap 4 in thick overhanging 2 in all round (`upper`), a flue opening (firebox material) 8 x 8 in on top. Ground: the body bottom is the lowest `groundAt` of its four footprint corners (as building chimneys), the hearth floor the highest, so it never floats. The body helpers are generator closures today: draw it where `buildFireplaceBody`'s ctx exists (a site pass in `twin_generator.js` after the building loop, or a ctx factory exported for `twin_yard.js`); the implementer picks one, keeps porch/room output byte-identical, and states the choice in the report. Library `model` insert as room fireplaces. Low: as the existing tier rules for fireplace bodies.
- **Fire:** the fire, flames, embers, smoke and fire light reuse `effects/fireplace_fixtures.js` and `live/emitters.js`, keyed by the `yard_fire` id kind; `fire.switch` an entity as room fireplaces (no HA: `fire.on` drives it).
- **Fit** (card warnings, never red, kind `overlap`): footprint (body plus hearth) overlaps a building footprint, a pool, a fire pit or another outdoor fireplace: "The fireplace overlaps {name}.".
- **Ops and Argyle:** the generic site list ops (as `fire_pit`): list name `fireplaces` added to the site lists in `twin_model_ops.py` (add/update/delete/move, materials parts `surround, upper, outside, mantel, hearth`), `twin_site_shapes.py` where a site kind is listed, `twin_draft.py`/`twin_store.py` routing as `fire_pit`. The Argyle site tool line names `fireplaces` and its fields. Every Argyle capability has the hand path below.
- **Hand path:** an **Outdoor fireplace** tool on the yard shelf beside Fire pit (icon in `icons.js`): click the ground; hint "Click the yard where the fireplace goes."; the firebox faces the camera side. Move and rotate handles as fire pits (live drag). Card: Width, Depth, Height, Chimney height, rotation, the room fireplace card's firebox/mantel/hearth/band/model/fire fields, materials Surround/Upper/Outside/Mantel/Hearth, fit warnings, the cost line. Scene row under the yard, search, visibility, lock; crumbs "Outdoor fireplace"; delete dialog "Delete this fireplace?" / "Undo restores the fireplace.". One undo step per edit.
- **Bake:** `+yard-fireplaces-1` in the stamp list only when a settled outdoor fireplace exists; the geometry key adds `site.fireplaces` only when the list is non-empty (as `grade_marks`), so other houses keep their keys.
- **Cost:** at most 5 slot draws per level of yard (surround, upper, outside, firebox, mantel, hearth merged per slot across all outdoor fireplaces) plus the existing fire draws; no new programs; tris reported at High and Low; drag timing reported.
- **Demo:** `tools/demo_seed.py` gains an invented patio yard with one outdoor fireplace (fire on, band and full mantel, chimney 5 ft); shot `twin-yard-fireplace` framing it from the patio; existing shots unchanged.
- **7b copy fixes (both mirrors):** the overlap label says "a bathroom run" for `kind: "bath"` (`twin_runs.py` ~1019, `kitchen_runs.js` ~759) with a contract case; `editor/transform_caps.js` ~177/185/188 say "tub" for `bath_floor`; the `faucet_model` refusal on drawers, tower, knee and filler is "Only a vanity or tub takes a faucet model."; `faucet_model` is dropped when a tub's `filler` becomes `none` (`run_shelf.js` ~93 and the canonical form in both mirrors).
- **Tests first:** contract both mirrors (canonical, every refusal, ranges, id), ops (add, update, move, rotate, delete, materials), geometry (body at 0/90/37 degrees, closed back, chimney 0 and 5 ft, cap, ground on a slope: bottom at the low corner, hearth at the high, band and full mantel, model fit, Low), porch/room fireplace and fire pit fingerprints unchanged, fire emitter for the new kind, bake stamp and geometry key only when present, editor (tool, card controls, handles, scene row, delete dialog), scene parity, edit parity (add, move, update height), cost pin, the four copy fixes.

## Task 29: land piece 6 (final)

Caps entry, version bump, Tailwind rebuild, look check (overview, yard focus, fireplace close-up with fire on, High and Low), final review, `em.py ready`, plain `em.py land`.
