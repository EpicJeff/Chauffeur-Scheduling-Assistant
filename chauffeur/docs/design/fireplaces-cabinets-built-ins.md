# Room fireplaces, cabinets, islands, built-ins, outdoor fireplaces

Build 52a72a. Owner order (2026-12-16): room fireplaces first, then cabinets, islands, built-ins, outdoor fireplaces. Each piece lands on its own and is usable the day it lands.

Nothing a person can do today is removed. The legacy `building.fixtures` rect boxes (counter, vanity, fridge) keep drawing as they do.

## Shared rules

- **Hand path and Argyle parity.** Every piece gets a tool, a Properties card, handles, a Scene row (search, visibility, lock) and one undo step per edit. Argyle gets add/update/delete ops in the same shape. Python validates and JS mirrors it, with a contract test on each side.
- **Materials** come from the Library through material slots, the same as porch fireplaces. No new texture units: slots reuse existing kits.
- **Draw cost.** Geometry merges per material slot. Each piece reports draws, triangles and any new programs, measured on demo data at High. The bake reruns once only for houses that hold the new piece kind (a bake key stamp that is present only when the piece is).
- **Fit is never silent.** A piece that does not fit is drawn with its overrun in red, and the card says by how much. Nothing shrinks on its own.

## Piece 1: room fireplaces, plus the porch mantel corner fix

**What the owner can do once it lands:** put a fireplace on any wall of a room, with the same firebox, mantel, hearth, Library insert model, fire switch and materials as a porch fireplace. A porch fireplace at a corner no longer pokes its mantel through the corner post.

### Record

`building.fireplaces[]` (new list, cap 40):

```
{id: "fire:<n>", host: {wall, side: "left"|"right"}, at, placement: "breast"|"flush",
 width_ft 3-12 (6), depth_ft 1-4 (2; breast only), surround_ft 2.5-20 (4.5),
 firebox {width_in 18-72, height_in 18-48}, mantel?, hearth?, model?,
 fire {switch?, on}, materials {surround, upper, outside, mantel, hearth}}
```

Ranges, defaults and the canonical form (defaults dropped) match `porch_fireplaces.js`. `at` is the centre along the wall in feet from the wall's first joint, and `side` is the room face. The room is the one on that face, at the wall's level.

### Placements

- **Breast:** a box that stands out into the room by `depth_ft`, from the room floor to its ceiling. The ceiling is the room's flat ceiling where one is set, otherwise the level ceiling. Under a vaulted room it follows the roof underside, using the same cell-plane clipping as the porch inset. It works on any wall. The firebox is recessed into the breast.
- **Flush:** the surround face sits on the wall face and the firebox is recessed into the wall. Exterior walls only, because the box behind the wall becomes an outside **chase** clad in the Outside material (default: the house siding). The chase runs from the foundation to the wall top. The wall gets a cut at the firebox opening, through the same span machinery that openings use. On an interior wall the card offers Breast only and says why.
- **Chimney above the roof:** a card button, **Add chimney above**, places the existing chimney piece over the fireplace body, sized to it, for both placements on an exterior wall. The chimney stays its own piece with its own card. This only adds an easier way to place one.

### Rules

- **Overlap.** A fireplace refuses to overlap doors, windows or another fireplace on the same wall face, and must fit between the wall ends, less the thickness of the walls that join there. The message names what it hits, as porch fireplaces do today.
- **Mantel ends (both kinds; this fixes the corner bug).** The mantel overhangs each side by 2 in unless something stands within 2 in of that side. That can be a room wall meeting the host wall, or, on a porch, a corner post, a porch side or a polygon edge. On that side the mantel stops at the body. The hearth gets the same rule.
- **Default materials (rooms):** Surround uses the fireplace surround role, as on porches. Upper uses the room's wall finish. Mantel and hearth match porches.

### Geometry and code

- Pull the porch fireplace body out of `twin_generator.js` (the inline block around lines 5690 to 6380) into a shared `static/twin/fireplace_body.js`. It takes a frame (plan origin, axis, floor, top cells, placement) and returns slot parts. Porch fireplaces and room fireplaces both call it. Porch output must stay identical: the existing porch geometry tests (`test_twin_porch_fireplace_geometry_js.py`) and parity corpus are the guard, with no rebake for porch houses.
- Fire, flames, embers, smoke and the fire light reuse `effects/fireplace_fixtures.js` and `live/emitters.js`, keyed by the new id kind.
- **Cost:** the same as a porch fireplace. Up to 6 slot draws per fireplace (surround, upper, outside, firebox, mantel, hearth), plus the existing fire draws. No new programs. Triangles are measured and reported.
- **Bake stamp:** `+room-fireplaces-1` only when a settled room fireplace exists. Porch houses get `+mantel-ends-1` only where the corner rule actually trims a mantel.

### Hand path

- A **Fireplace** tool beside Door and Window: click a wall face in a room.
- The card reuses the porch fireplace card fields, with Placement Breast/Flush, **Add chimney above** and the fit message.
- Slide and width handles. A Scene row under its room.
- Argyle: `add_fireplace(building, wall, side?, at?, placement?, ...)`, `update_fireplace`, `delete_fireplace`.

### Tests

Contract (Python and JS mirror), ops, geometry (breast, flush chase and wall cut, vaulted ceiling, mantel ends at a room corner and a porch corner post), editor card, scene parity, edit parity corpus, bake key, and a demo shot of a living-room breast fireplace on invented data.

## Piece 2: kitchen runs on walls

**What the owner can do once it lands:** lay out a full kitchen along walls, with counters, uppers, appliances and corners, in a chosen style.

- **Record:** `building.runs[]`, `{id "run:<n>", kind "kitchen", host {wall, side}, at (run start), elements[], style{}, materials{}}`. Each element is `{type, width_in, upper?: {type, ...}, model?}`. The run is as wide as its elements add up to.
- **Base element types:** base (doors or a drawer stack), sink base, dishwasher, range, cooktop base, oven tower (wall oven plus microwave, or a double oven), fridge (bare or panelled), tall pantry, filler, corner (blind or lazy susan; set automatically).
- **Upper types:** cabinet, glass cabinet, open shelf, hood, none.
- **Counter and backsplash:** the counter is continuous across base elements and breaks at tall elements. The backsplash runs up to the uppers.
- **Windows and doors:** uppers stop at a window. Base elements continue under a sill that clears the counter height. A door blocks the run, and the fit check reports it.
- **Corners:** two runs that meet at a wall corner are detected. The counter is mitred and the corner element is set for you.
- **Style:** door style (slab, shaker, raised panel, glass), hardware (bar, knob, cup, none), toe kick, crown.
- **Material slots:** box, doors, counter, backsplash, hardware, appliance.
- **Appliances** are procedural stainless by default. A Library model fits the element slot, like the fireplace model fit.
- **Cost:** door rails, panels and pulls are real geometry, merged per slot across the house. That is about 6 draws for every run together, roughly 3k triangles for a 20-door kitchen. Below High, door rails and pulls drop to flat fronts. No new textures.

## Piece 3: islands

**What the owner can do once it lands:** add a kitchen island anywhere on a floor.

- A floor-hosted run: `{host {floor}, at, rotation, faces: front|both, seating {side, overhang_in}, waterfall {left, right}}`. It uses the same elements, styles and slots as piece 2.
- The fit check is against room walls and other pieces, keeping a 36 in clear walkway (a warning, not a refusal).

## Piece 4: built-ins

**What the owner can do once it lands:** add bookcases, closed cabinets, a desk, a window seat or a bench with lockers to any wall.

- A run of kind `built_in`, with element types shelves, cabinet, desk, window seat (sits under a window and wraps it) and bench with lockers. It uses the same styles and slots.

## Piece 5: standalone outdoor fireplace

**What the owner can do once it lands:** place a freestanding masonry fireplace in the yard.

- A yard piece: `{at, rotation, width_ft, depth_ft, height_ft, chimney {height_ft}, hearth?, mantel?, fire, materials}`.
- It is built by the shared `fireplace_body.js` with a closed back and its own chimney stack and cap. It stands on the ground, using the ground height at its footprint.
