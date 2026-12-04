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

## Piece 4: covered patio with closed ends

**Owner's case.** The pool house patio is a walled shed roof (x 29.5 to 38,
pitch 3, low edge x = 38) over the Pool Porch (x 31 to 38), with posts at the
outer corners. Its rake ends (y = 0, y = 22) line up with the pool house's
outer walls and are open today.

**Setting.** The roof card's *Ends* gets **Closed** for a walled roof, the
same Open / Closed choice awnings have, stored the same way (`ends:
{"<edge>": "closed"}`). Offered only on a rake end (gable or clipped edge)
over an open porch side, a porch edge with no house wall under it. Argyle
sets it through the same roof edit. Nothing adds it on its own.

**Closed builds**, in the house's outer wall plane when one lines up within
1 ft of the edge, else on the porch edge:

- a beam 0.5 ft wide by 0.75 ft deep, its top at the porch's flat ceiling,
  from the house wall to the post, in trim;
- a wall on the beam up to the roof underside, with the house wall's
  thickness and siding, following the roof slope like a gable end;
- the porch's flat ceiling and posts, unchanged.

Rain, sky light and the bake treat it as ordinary wall.

## Cost

No new shaders, samplers or textures. Piece 3 changes wall triangles only.
Piece 4 adds two wall sections and two beams to the existing siding and trim
batches: expect +2 to 4 draws on the owner's house with both ends closed.
Before (High): 427 draws, 2.43M triangles, 190 programs. One lighting rebake.

## Proof

Owner-house captures before and after: overview, front bay, pool house,
patio outside and under. Node tests: a wall under two roofs takes the lower;
one roof is unchanged; no gap above the bay roof; interior wall under flat
ceilings; a closed end's beam and wall sit in the house wall plane up to the
roof underside; Closed refused on an eave or a walled side; Open removes it.

## Once it lands

Close the pool house patio ends from the roof card or Argyle. The front bay
stops at its own roof, as does any wall with its own roof and no floor above.
