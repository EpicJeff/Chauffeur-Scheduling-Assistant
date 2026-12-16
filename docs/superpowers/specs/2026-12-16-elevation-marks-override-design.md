# Elevation points and lines move the ground they sit on

Bug fix. Follows `2026-12-11-sloped-pads-design.md` (piece 2).

## What is wrong

Elevation points and lines are applied *under* the pads. The ground is built as
datum 0, then marks, then pads, and a pad's inside replaces whatever is below it
(`groundAt` in `static/twin/twin_ground.js`, `ground_at` in
`services/twin_terrain.py`, the ordered layers in `static/twin/grass_lawn_texture.js`).
On a yard covered by lawn or patio pads, which is most real yards, a mark changes
nothing you can see: the pad hides it, and only the strip outside every pad and
its slope band moves.

## The fix

Marks become the last layer. The ground is datum 0, then pads exactly as today,
then each mark in order: a smoothstep blend from the pads-and-ground surface
toward the mark's height within its blend distance. At the point or line the
ground is the mark's height; at the blend distance it is back to whatever the
pads and natural ground give.

- Marks win over every pad they reach: lawn, paved, walled or holding the
  pool (owner rule: one behaviour, no exceptions). Pads with no mark near them
  are unchanged to the bit.
- Structure on a pad follows the shaped ground, so nothing floats or sinks:
  - Retaining walls: the body already samples the ground on both sides; every
    other reader of a wall top (snap heights, line-fixture anchors, the Python
    mirror) reads the same sampled top, so fixtures stay on the wall.
  - Stairs on a pad edge: the top and the fall read the actual ground inside and
    outside the edge when a mark reaches it; with no mark nearby they are exactly
    as today.
  - The pool already sits on the ground at its first corner, so it moves with it.
- Reference slope scene: its lower-lawn fall lines move so they shape the lower
  lawn only and stop at the patio wall, as the scene intends.
- Buildings: a mark that would reach under a building is still dropped on read,
  with its note, as today.
- Height left blank ("follow the ground there") samples the full surface,
  pads included, so a blank-height mark sits flush and only its neighbours move.
- Order between marks is unchanged (list order, later wins).

## Everything that reads the ground

All of these change order the same way and stay in parity:

- JS `groundAt` and Python `ground_at` (the parity corpus gains cases with marks
  inside and across pads, inside sloped pads and beside sharp edges).
- Lawn grade raster (`grass_lawn_texture.js`): marks append after pads in the
  ordered layer list instead of before; the per-bin fallback keeps the same
  order.
- Terrain mesh extra vertices at marks, building footprint ground, anchor wall
  tops, wet caps and the editor overlay read `groundAt`, so they follow.
- Pad validation that checks a pad's surface against buildings already samples
  `ground_at` with marks.
- Bake: the bake generator version (`static/twin/bake/key_inputs.js`) gains a
  suffix only when the plan has marks, the way open dormers do, so lots with
  marks re-bake once and every other lot keeps its bake.

## Cost

Same work as today in a different order: no new passes, draws, triangles,
shaders or texture units. `groundAt` timings re-measured with
`tests/test_twin_grade_marks.py --measure` at 0/10/60 marks and reported; a lot
with no marks takes the exact same path.

## Checks

- Parity corpus and grade-mark tests green, plus new cases: a point inside a flat
  pad reaches its height at the point and the pad height at the blend distance;
  a line across a sloped pad; a mark beside a sharp edge.
- Look check in Chrome on demo data: a lawn pad with a point and a berm line on
  it, before and after, in the default overview, the yard focus and a low close
  view; the reference slope scene re-captured.

## Pieces

One piece: the fix lands whole.
