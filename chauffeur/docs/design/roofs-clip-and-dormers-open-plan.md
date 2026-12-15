# Plan: roofs clip, dormers open

Design: docs/design/roofs-clip-and-dormers-open.md (approved 2026-12-15).
All paths under `chauffeur/`. Tests are plain scripts run from `chauffeur/`.

## Shared interface (twin_roof.js)

Both pieces build on these; names are fixed.

```js
// Keep only what lies below every covering roof's underside (top plane minus
// thickness, plus tuck). Triangles outside every cover pass unchanged.
export function clipTrianglesBelowRoofs(positions, covers, { thickness, tuck = 0.05 } = {})
// Keep only what lies above the top surface of the roofs a piece stands on.
export function clipTrianglesAboveRoofTops(positions, supports)
// Which sections a piece is under / stands on, from its base height and plan footprint.
export function roofsOver(sections, footprint, baseZ)      // roofs whose underside is above baseZ
export function roofsUnder(sections, footprint, baseZ, topZ) // roofs the piece stands on
```

`positions` are flat building-local [x, y, z] triples (z up, the frame
`createSectionClipper` already uses). Both reuse `createSectionClipper`'s face
walk; no second clipping algorithm. Exempt from both: chimneys, flues, vents,
solar panels, and a dormer's own walls against its parent's top (they stand on
it and rise through by design).

## Task 1: Roofs clip what is under them (Codex), piece 1

- `static/twin/twin_roof.js`: the four functions above.
- `static/twin/twin_generator.js`:
  - porch posts (`columnResult`): build the post prism to a safe height (the
    highest roof face over its footprint or the current fallback), then
    `clipTrianglesBelowRoofs` with the covering sections. Keep `fullBox` equal
    to the clipped geometry's bounds (selection and pick boxes follow).
  - porch beams, screens and sides: same clip.
  - wall siding/trim whose base is under a roof: clip below that roof.
  - dormer cheeks and fronts, and upper walls standing on a lower roof:
    `clipTrianglesAboveRoofTops` with the roofs they stand on (the dormer's
    parent plus any lower roof under its face).
  - patch paths (`structure_patch.js`, post move/size in place) produce the
    same geometry as a full build.
- Tests first:
  - `tests/test_twin_roof_through_js.py` + `tests/twin_through_roof_probe.mjs`:
    builds invented houses through the real generator in node (porch under
    gable, hip and shed; 1 ft post at eave, at hip, at valley; post whose centre
    is outside the roof; dormer flush with the eave line, mid-slope, across a
    hip; upper wall on a lower gable) and casts vertical rays over each roof
    face: zero post/wall/trim triangles above an underside, zero standing
    pieces below a top. Chimney fixture still passes through.
  - Unit cases for the four functions in `tests/test_twin_roof_js.py`.
  - Existing gate: test_twin_porch_posts_js, test_twin_porch_framing_js,
    test_twin_roof_seams_js, test_twin_roof_covered_js, test_twin_roof_joins_js,
    test_twin_wall_roof_contact_js, test_twin_roof_tuck_js, test_twin_roof_patch_js,
    test_twin_porch_posts_editor_js.
- Probe CLI: `node tests/twin_through_roof_probe.mjs --house <export.json>`
  prints hits; I run it on the owner export (never committed).
- Cost: report draws, triangles and rebuild time on the fixtures before/after.

## Task 2: Piece 1 review, looks, land

Gemini review. I capture front-porch-roofs and dormer-cheek-east on the owner
house (kept local) and invented-house shots for chat; capabilities entry,
version bump, `em.py land --piece "Roofs clip what is under them"`.

## Task 3: Dormers open into rooms (Codex), piece 2

- Parent roof: skin, underside, soffit and trim removed inside the dormer's
  wall outline (a cut registered like the existing solid trim cuts).
- Room below (or attic): ceiling opened over the same outline; dormer cheeks
  and front drawn inside with the room's wall finish down to the ceiling
  line; dormer roof underside drawn as ceiling with the room's ceiling finish;
  dormer openings show from inside.
- Viewer cutaways, level hiding and editor selection treat the dormer interior
  as part of the room below.
- Tests first: `tests/test_twin_dormer_open_js.py` (hole in parent roof and
  ceiling, interior faces close the opening per seam probe, no exterior face
  inside, attic case, dormer across a hip).
- Gate: Task 1 tests plus test_twin_ceiling_roof_slots_js, room ceiling tests.

## Task 4: Piece 2 review, looks, land

Gemini review; capture the dormer from inside the upper room and the street;
capabilities, version, final `em.py land`. Note: one lighting rebake.
