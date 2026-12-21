# Plan: stair wall fit (design: stair-wall-fit.md)

Maker split: Codex implements every task (test-first integration in shared stair/generator code);
Gemini reviews each piece; Claude (manager) runs the look check and before/after shots.

## Piece 1: railings and openings

**Task 1. Floor band counts as wall** (Codex)
- `static/twin/twin_stairs.js` `edgeWallTest`: for a wall with no `height`, or
  `height >= (level.ceiling || 8) - 1e-6`, `top` becomes the elevation of the lowest
  non-ghost/proposal level above the wall's level (when there is one, and it is higher).
  Shorter walls unchanged. Opening sill/head test unchanged.
- Tests first (new `tests/test_twin_stair_floor_band_js.py`): two storeys, L1 ceiling 8,
  L2 elevation 9 (1 ft band); stair along an L1 wall full height and an L2 wall above:
  `railingStretches` side along the wall is one `wall` run; same with a 4 ft wall is `open`
  at the top; the generated rail has no balusters/newels mid run on that side.

**Task 2. Openings trimmed to the room** (Codex)
- New helper (`static/twin/twin_ceilings.js`, exported): `trimHole(hole, polygon)` ->
  list of polygons = hole intersected with polygon (convex clip of hole triangles,
  `clipHalf` from `pool_features.js` or a local copy if import order forbids).
- Call sites that today use `hole.every(p => contains(poly, p))`:
  `twin_generator.js` room slab cuts (~4517), roof flat cap (~4675), `drawFlatCeiling`
  (~4833), hole edge faces (~5213), `twin_view.js` ~2466 and ~3729 previews.
  Holes fully inside stay exactly as today (same geometry bytes, bake keys unchanged).
  Holes crossing the outline: subtract the trimmed parts with `cutPolygons`
  (a hole touching the outline cannot be a triangulation hole). Edge faces run only along
  the trimmed outline's interior edges, not along the wall line.
- Tests first (new `tests/test_twin_stair_trimmed_hole_js.py`): stair 4 in wider than a
  stairwell bounded by walls: L2 slab and L1 flat ceiling both have the hole (area check,
  hole trimmed to the room); a stair fully inside gives byte-identical slab positions to
  before; a stair whose hole is fully outside the room cuts nothing.

## Piece 2: Auto width

**Task 3. Server fit** (Codex) `services/twin_stairs.py` `fit_stair_width(building, stair)`;
`twin_model_ops.py` add/update_stair accept `width: 'auto'` / `width_auto`; re-fit Auto
stairs after wall-changing ops; agent tool text. Python tests.

**Task 4. Editor** (Codex) JS mirror `fitStairWidth` in `twin_stairs.js` with parity test;
`stair_shelf.js` Auto toggle (typing a width turns it off; greyed on L/U with reason);
`draw.js` Add stair starts on Auto when both sides have walls. JS tests.

**Task 5. Look check** (Claude): before/after shots of stairwell from below and landing,
default overview, for each piece.
