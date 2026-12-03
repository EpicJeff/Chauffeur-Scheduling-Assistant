# Roofs join cleanly with other roofs and walls

Owner request 2026-12-03. Four pieces, in landing order. Each is proved with
captures of the owner's house before and after (default overview, building
focus, close-up of the join, and one view from inside or under it).

## What is wrong today (read in code, checked on the owner's export)

- **Roofs only trim their top skin.** `twin_roof.js roofMesh` builds the
  upper envelope, so where two roofs overlap only the higher surface shows.
  But the walled group is built with `retainLower: true`: the lower roof's
  piece under the higher one is kept, and the generator gives every kept
  piece a thickness band, a soffit underside and fascia. That kept piece is
  what shows inside when a roof is overdrawn into another.
- **Supported roofs (awnings) are never trimmed by house roofs.** Each one is
  its own envelope (`twin_generator.js` ~1195). An awning drawn into the
  house roof pokes through; one drawn short leaves a gap.
- **Pool house patio.** It is a walled shed roof (29.5 to 38 ft, pitch 3)
  overlapping the pool house gable (pitch 11). At its high edge the shed sits
  0.75 ft above the gable surface, so a siding step fills the gap. The two
  planes actually meet 1.1 ft further in (x = 28.4).
- **First-floor wall up to the upper roof (likely cause).** A wall's top is
  the HIGHEST roof among those whose plate is near its storey
  (`heightAt(storeyRoof.sections)`, ~1600). On the main house the Office's
  east wall (x = 59, y 44 to 53.5) has no second floor above it and sits
  under both the low first-floor gable and the second-floor gable, so it
  rises to the upper one. Piece 3 confirms this in the browser before any
  change.

## Piece 1: roof to roof trim (this build)

Rule: every roof is a solid slab (top surface down to its thickness). Where
two roofs overlap in plan, the one that runs into the other is trimmed:

- A roof keeps the part of its slab that is **above** the other roof's top
  (it wins there), or that passes fully **below** the other roof's soffit
  (a lower roof running under an upper eave), outside the building walls.
- Everything that lands inside the other roof's slab, or under it and inside
  the walls the other roof covers, is removed. The cut runs along the
  intersection line of the two surfaces, so the join reads as a clean valley.
- The trim applies to the whole roof assembly: top, thickness band, soffit
  underside, fascia/rake boards and gutters. No band, fascia or gutter runs
  along a line where a roof dies into another roof.
- A supported roof meeting a house roof is always the one trimmed. A house
  roof is never trimmed by an awning. An awning is cut only inside the house
  walls, where the house roof is above it. Outside the walls it is never cut:
  an awning tucked under an eave keeps its full extent and stays on its wall,
  even where it grazes the house slab (owner call 2026-12-03).
- Overdrawing is the intended way to join: draw a roof into another and the
  result is clean, with no gap and nothing showing inside.

All of it is plan-space convex clipping on the planes we already have
(`clip`, `subtract` in `twin_roof.js`); the per-pair conditions are linear,
so no new geometry kernel is needed.

## Piece 2: a high edge joins the roof it meets (this build)

A shed roof's high edge (supported or walled) that ends on or near another
roof, within 3 ft in plan, extends up its own slope until it meets that
roof's surface, and piece 1 trims it there. Nothing is stored: move or
delete either roof and the join follows. The extension is capped at 6 ft;
past that the edge is left as drawn. The pool house patio joins its gable
with no edit.

## Piece 3: wall tops stop at the lowest roof over them (next build)

First confirm the cause on the owner's house in the browser. The planned fix:
a wall's top uses the lowest roof above its floor at each point
(`lowestRoofAbove`, already in `twin_roof.js`) instead of the highest, then
the existing caps (floor slab above, visible envelope). Where a room has the
flat ceiling from the ceilings build (db2274), an interior wall between two
flat-ceiling rooms stops at that ceiling.

## Piece 4: covered patio (next build)

A roof edge over an open porch side (a rake end of a shed or gable roof)
gets a **Closed end** setting. Closed builds, in the plane of the house's
outer wall when one lines up within 1 ft, else on the edge:

- a beam at the porch's flat ceiling height, from the post to the house;
- a real wall section on the beam, up to the roof underside, with the
  house wall's siding and thickness (its own siding choice if set);
- the porch's flat ceiling (from db2274) and the existing porch posts.

It is an ordinary edge setting: a person sets it on the roof card, Argyle
through the same edit, and the generator never adds it on its own.

## Cost

Pieces 1 to 3 are build-time geometry only: no new shaders, samplers or
draws; triangle counts change by the trimmed pieces only. Piece 4 adds the
beam and end walls to existing material batches (expect +2 to 4 draws on the
owner's house). Each landing reports draws, triangles, programs and the
buildTwin time on the owner's house. One lighting rebake per landing.

## Delivery

This build lands pieces 1 and 2. They share the trim code, and the pool
house patio join is the proof. Usable the day it lands: overdraw any roof
into another and get a clean join. Pieces 3 and 4 follow as their own builds
from this design, after the ceilings build lands, because both build on its
flat ceilings.

## Tests

Node tests on small plans: two overlapping gables (no kept piece under the
winner, no band or fascia on the valley line); a shed overdrawn into a gable
(cut at the intersection, soffit trimmed); an awning into a house roof (the
awning is trimmed, the house roof is unchanged); a high edge 1 ft short of a
gable (extends and meets it); 8 ft short (unchanged); gutters stop at a
trimmed eave. Plus the owner-house before/after captures and cost numbers.
