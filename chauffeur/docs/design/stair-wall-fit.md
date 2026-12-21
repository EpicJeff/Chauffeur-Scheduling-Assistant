# Stairs: wall rails through the floor band, openings that always cut, Auto width

Owner-reported 2026-12-20: wall handrails break into a short balustrade where the rail
passes between storeys, and a stair a little too wide never cuts the floor above.

## Causes (read in code)

1. `edgeWallTest` (`static/twin/twin_stairs.js`) spans a wall from its level's elevation up to
   `elevation + (wall.height || level.ceiling)`. The rail sample (tread + 3 ft) crosses the
   floor band between that line and the next level's floor (slab 0.8 ft plus any plenum), finds no
   wall, and classifies a short `open` run: two newels and balusters mid wall rail. Straight,
   L/U path stairs and the upstairs guard all use this test.
2. Every stair hole is all or nothing: floor slabs (`twin_generator.js` room floors),
   flat ceilings (`drawFlatCeiling`), flat caps under roofs and the hole's edge faces keep a
   hole only when *every* corner is inside the room/outline. A stair that pokes past a wall
   line loses its hole on every one of them.

## Fixes

1. **Floor band counts as wall.** A wall at its level's full height (no `height`, or
   `height >= level.ceiling`) extends up to the next level's floor (`next.elevation`) in
   `edgeWallTest`. Openings keep their own sill/head test. Shorter walls (knee walls,
   half walls) are unchanged.
2. **Openings are trimmed, not dropped.** Each hole is intersected with the room or outline
   it cuts (convex-clip of the hole's triangles against the room, the same `clipHalf`
   machinery as `cutPolygons`); empty results are skipped. Applies to the slab holes,
   flat ceiling cuts, the roof flat cap and the hole edge faces, so all four agree.
3. **Auto width.** New stair field `width_auto: true`. `width` stays a real number so every
   reader (geometry, railings, clearance, collisions, Argyle) is unchanged; Auto only rewrites it.
   - Fit (straight stairs): find walls on the stair's level and the level it reaches,
     parallel within 10 degrees, overlapping the run. Nearest wall face each side of the
     centreline. Both sides found and clear width 2 to 8 ft: width = clear width, centreline
     moves to the middle. One side only: typed width kept, stair slides snug to that wall face.
     None: unchanged.
   - Fit runs on the server (`services/twin_stairs.py`, `fit_stair_width`) when a stair is
     added or updated with Auto, and after any op that changes a wall on a level an Auto stair
     touches, so moving a wall carries the stair with it. A JS mirror
     (`twin_stairs.js`) drives the Add stair preview; a parity test keeps the two equal.
   - Width field: number input plus an **Auto** toggle. Typing a width turns Auto off.
   - New stairs: Auto is on when the first drawn flight has walls on both sides; otherwise
     3 ft as now.
   - Argyle: `add_stair` / `update_stair` accept `width: "auto"`.
   - L and U stairs: Auto is not offered yet (the toggle is greyed with a one-line reason);
     fixes 1 and 2 still cover them.

## Cost

No new draws or materials. Trimmed holes add a few triangles per stair. The fit is plan
maths on save, not per frame.

## Pieces

1. **Railings and openings fixed** (fixes 1 and 2): existing stairs get a continuous wall
   rail through the floor band, and any stair that overlaps a wall still cuts the floor above.
2. **Auto width** (fix 3): pick Auto and the stair fills wall to wall, and follows the walls.

## Tests

- Railing: a stair along a wall whose rail crosses the floor band gives one `wall` run
  (JS test beside `test_twin_stairs_js.py`); a half-height wall still gives `open`.
- Openings: a stair 4 in wider than the stairwell still cuts slab and ceiling, trimmed to
  the room (`test_twin_stairwell_ceilings_js.py` neighbour).
- Auto: fit between two walls, one wall, no wall, wall move re-fits, width typed turns Auto
  off, Python/JS parity, agent `width: "auto"`.
- Look check: before/after shots of the stairwell from below and from the landing.
