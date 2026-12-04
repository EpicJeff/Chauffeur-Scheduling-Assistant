# Wall tops and covered patio (roof joins pieces 3 and 4)

Build 079509, from `docs/design/roof-joins.md` pieces 3 and 4, now that flat
ceilings (v2.499.1037) have landed. Both land together.

## Piece 3: a wall stops at the lowest roof over it

**Owner's case.** The front bay on the main house (x 43 to 53, jutting 1 ft
to y = 0) has its own small hip roof (roof:1, plate 10). Its walls rise past
that roof to the big front gable's rake (roof 57976c, plate 10.08, gable end
at y = 0.6, 1 ft overhang), about 21 ft at the middle. Owner rule: a wall
with no floor above it stops at the roof over it.

**Cause.** A wall's top is capped by the *highest* of its storey's roofs
(`heightAt(storeyRoof.sections)` in the wall `limits`, `twin_generator.js`).
Both roofs count as first-floor roofs and the bay wall sits under the
gable's overhang, so it takes the rake.

**Fix.** At each point along the wall, the top is the *lowest* storey roof
above the floor that covers both wall faces (`lowestRoofAbove` in
`twin_roof.js`), then the existing caps (floor slab above, visible envelope).
A wall under one roof is unchanged. An interior wall between two rooms with
flat ceilings stops at the lower ceiling.

**No holes.** Above the bay roof, the gable end is carried by the wall behind
the bay (here the second-floor wall at y = 1) or by the gable fill the
generator already draws for an unowned gable end. Where that wall starts
above the bay roof, it reaches down to meet the bay roof so no strip is
open. The captures prove it.

**A roof tucked under another stops there (owner, after approval).** Where a
walled roof runs under another walled roof of the same storey (the pool house
gable under the patio shed, x 29.5 to 31), the lower roof is clipped at the
upper roof's footprint, as on the real pool house: one roof over the patio,
and the gable wall runs continuously up to the shed's underside. Gutters, eave
streams and rain follow the clipped roof. The wall rule only counts the roof
that is actually there, so those pool-house end walls keep their full height.
The front bay is unaffected: the bay's front strip lies outside the gable's
footprint (under its overhang only).

**Storey and footprint boundaries.** Each walled roof belongs to the lowest
level whose plate window contains it, even when adjacent windows overlap.
Only roofs assigned to that same level tuck one another. Wall membership
uses the authored footprint; uphill growth cannot claim another wall.

**Partial gable walls.** An aligned wall covering only part of a gable end
owns that span. The generator fills the two remaining wings, meeting the
wall edges without duplicate coplanar siding. This also changes a
single-roof house with a partial end wall and must enter the landing bake
stamp's scope. A carry to a lower roof is limited to the contact span at or
above the supporting floor, including a roof that crosses that floor.

## Flat ceilings stay under the roof (owner bug, added to this build)

**Seen.** On the main house's upper floor, flat ceiling slabs stick up through
the gable roofs and run out past the roof edges and gable ends.

**Rule.** A flat ceiling is the lower of its flat line and the underside of
the roof that is actually over it (tucked roofs included). Where the roof is
higher it stays flat; where the roof comes down it follows the roof underside,
like an attic room's knee-wall slope. No part of a ceiling is ever above the
roof's underside, and no part is drawn outside the roof's plan coverage on a
top floor. The ceiling meets the roof underside measured square to the slope,
so a steep roof does not let it show through.

**Not roofed yet (owner, 2026-12-04).** A building with no roof drawn over a
level keeps flat ceilings there while it is being modelled. Once a roof is
drawn over that building, ceilings stop at it and no part runs outside it.

**Why it failed before.** The flat-ceilings build had this rule, proved on
invented houses only. The fix starts on the owner's export: find which
ceiling pieces break the rule and which code path drew them (for example a
roof left out of the room's roof set by the storey filter, so the room falls
back to a flat slab), fix that path, and keep an offline owner-export check
in the tests so it cannot regress unseen.

## Stairwell ceilings (owner request, added to this build)

**Seen.** A stair cuts its opening through the ceiling below and the floor
above, and the rooms upstairs usually leave the stair out of their outline.
Nothing closes the opening: looking up the stair you see the floor's raw cut
and whatever roof is above.

**Rule.** Each stair gets a `ceiling` choice on the stair card (and through
Argyle's `update_stair`):
- **Flat** (default, also for existing stairs): a ceiling over the stair
  opening at the upper floor's ceiling line, under the same roof rule as any
  ceiling (never above the roof underside). Drawn only where no upstairs room
  ceiling already covers it.
- **Sloped**: a soffit parallel to the flight, from the lower floor's ceiling
  line at the foot of the stair to the upper floor's ceiling line at the head,
  so headroom stays constant. Short closing faces fill the sides and the foot
  between the soffit and the cut floor, so the shaft reads closed.
- Both: the floor cut gets its edge faces (slab thickness) so no raw cut
  shows. All of it in the ceiling material, in the existing ceiling batches:
  no new draws, materials or samplers. Stairs whose upper level is a porch or
  open air keep today's behaviour.
- Stairs are straight flights today. A stair whose opening is not under any
  upstairs level (open to a vaulted room) draws Flat at the roof.

**Piece.** Lands as its own piece after the ceilings piece: the owner can
pick Flat or Sloped per stair and see the stairwell closed.

## Piece 4: porch beams and gable ends (revised, owner photo of the front)

**Owner's case.** Two cases. First, the pool house patio: a walled shed roof
(x 29.5 to 38, pitch 3, low edge x = 38) over the Pool Porch (x 31 to 38), with
posts at the outer corners. Its rake ends (y = 0, y = 22) line up with the pool
house's outer walls and are open today. Second, the front porch gable. Today
its rake fascia stops short of the porch ceiling and leaves a gap. On the real
house a beam with trim runs across under the gable and all round the roof's
open edges. Some gables, the front porch and the upper centre gable, also have
a small roof running across the gable's base.

**Porch beam (automatic, like posts).** Every roof edge over an open porch side
(a porch edge with no house wall under it, eave or rake) gets a beam with trim,
0.5 ft wide by 0.75 ft deep. Its top sits at the porch's flat ceiling and it
runs post to post, or house wall to post. The rake fascia and the eave fascia
come down to meet it, so no gap is left. A roof on posts always has a beam, so
the beam is drawn by default. The porch card gets a **Beam** switch (on by
default; only `porch_beam: false` is stored) so nothing is forced. Argyle sets
it the same way.

**Gable end (per rake end, roof card *Ends*):**
- **Open:** today's look, plus the beam above.
- **Closed:** a wall on the beam up to the roof underside, with the house
  wall's thickness and siding, following the slope like a gable end. It goes in
  the house's outer wall plane when one lines up within 1 ft of the edge, else
  on the porch edge. Offered only over an open porch side.
- **Closed with roof across:** Closed, plus a small shed roof the full width of
  the gable at its base that fills the rake overhang and no more (owner): it
  runs from the gable wall out to the rake fascia line, never past it, rake
  edge to rake edge, with its low edge on the main roof's eave line and the
  main roof's pitch, in the main roof's material, so it reads as the eave
  carried across the gable flush with the roof. Fascia matches the eaves. Offered on any walled gable end, so it also works on
  a gable over a wall, like the upper centre gable.

Stored on the walled section as `gable_ends: {"<side>": "closed" | "pent"}`
(side x0/x1/y0/y1), open when absent. Walled sections already use `ends` for
gable/clip/hip per side, so the awning key cannot be reused. Argyle sets it through the same roof edit. Nothing but the beam
is added on its own.

Rain, sky light and the bake treat the wall as ordinary wall, and the small
roof as roof: it gets a drip edge but no gutter.

## Cost

No new shaders, samplers or textures. Piece 3 changes wall triangles only.
Beams join the existing trim batch, end walls the siding batch, and the small
roofs the roof batch. Expect +0 to 4 draws on the owner's house. A few hundred
triangles per porch. Before (High): 427 draws, 2.43M triangles, 190 programs.
One lighting rebake.

## Proof

Owner-house captures before and after: overview, front bay, pool house,
patio outside and under. Node tests: a wall under two roofs takes the lower;
one roof is unchanged; no gap above the bay roof; interior wall under flat
ceilings; a closed end's beam and wall sit in the house wall plane up to the
roof underside; the porch beam meets the rake fascia with no gap and the Beam
switch removes it; the roof across spans the gable at its base, on a porch
gable and on a gable over a wall; Closed refused on an eave or a walled side;
Open removes it.

## Once it lands

Porches get a beam under their open roof edges, with no gap at the gable
fascia. Close the pool house patio ends, or give a gable a small roof across
its base, from the roof card or Argyle. The front bay
stops at its own roof, as does any wall with its own roof and no floor above.
