# Roof gaps and dormer clipping

Build 0a6258. Owner bugs about roofs and porches, one build, two pieces:

- **Gap between roofs:** there are still gaps where roofs meet walls or other
  roofs. Owner picture: the front bay's small hip roof (main house `roof:1`,
  x 43 to 53, y 0 to 1, plate 10) under the big front gable (`57976c`, plate
  10.08). There is a see-through strip between the bay roof and the siding
  above it.
- **Dormers not clipped by their roof:** a dormer pokes down inside its
  parent roof, so it shows inside rooms (owner house: the dormer on the upper
  gable `923d34`, 12 ft wide, eave to crest).
- **Main roof runs on under the patio roof** (owner, added after the first
  design): on the pool house, the main gable (`20c704`, 0 to 31 x 0 to 22,
  ridge along y, pitch 11, plate 10, overhang 1) keeps its east eave,
  soffit, fascia and gutter under the patio shed (`79182d`, 29.5 to 38 x 0
  to 22, pitch 3, plate 10). The main roof's surface is below the shed in
  the whole overlap, so the solid trim never cuts it. Its eave drops to
  about 9.1 ft at x = 32 and shows under the patio roof and below its
  front edge.
- **Porch ends and beams don't line up** (owner, same day): on the pool
  house patio's front (y = 0) three faces sit in three planes. The rake
  fascia is at y = -1 (1 ft overhang), the automatic beam is centred on the
  porch edge (y = -0.25 to 0.25), and the closed end fill is on the wall
  line (y = 0). The authored posts (centre y = 0.33, 0.67 ft square) are
  4 in off the beam's centre. Beams also stop at the porch polygon rather
  than at the roof's corner, so beam, post, gutter end and fascia corner
  each end in a different place.

## Causes found in the code

**Dormer.** A dormer section has the parent's roof id (`roof: <parent>`).
`roofSolids` treats two sections with the same record owner as one roof
(`sameRoof`), so the solid trim that roof joins piece 1 added never runs
between a dormer and its parent. Only the top-skin envelope hides the
dormer's covered top. Its slab thickness, eave soffits and fascia at its
plate, its gutters, and its back gable triangle at the crest stay whole
under the parent's surface, in the attic and the rooms below.

**Bay gap (likely; confirmed on the export first).** Above a lower roof, a
gable end is carried down to meet it in `gableEnds(..., floor)`, but only
where the lower roof has an uncut height at both ends of the contact
(`uncutSectionHeight` must not be null). The bay hip's gable-end contact lies
in the bay's overhang band, outside its rect, so the carry is skipped. The
fill stops at the gable plate, and the L1 front wall is open behind the bay
(the bay is part of the room). That leaves an open strip between the bay roof
and the fill. Other contacts may fail the same way.

## The rule

**1. Watertight where a roof meets something.** Wherever a roof's edge runs
against a wall, a gable end or another roof, the surfaces close. Either the
siding comes down to the roof surface or the roof reaches the wall. You can
never see through the seam into the house or out the other side. This
covers walls, gable fills, carried gable ends, step faces and awnings. The
bay case is fixed by carrying the gable end down to the lower roof's actual
top surface, including its overhang band, wherever the lower roof is
in front of the end.

**2. A dormer is clipped by its roof.** Nothing of a dormer is drawn below
the parent roof's top surface: skin, slab thickness, soffits, fascia,
gutters, gable ends and rain. Implemented by treating a dormer and its parent
as two roofs in the solid trim, with the dormer always the one trimmed.
The parent roof stays closed underneath. Rooms and the attic see the
roof underside and ceilings exactly as without the dormer.

**3. A roof covered by another roof stops at it.** Where a lower roof runs
under a higher roof's plan area (the patio case), the lower roof ends at the
higher roof's edge line or wall line, whichever it reaches first. Its eave,
soffit, fascia, gutter and rain do not continue underneath. The higher
roof's closed edge (fascia or carried gable end) comes down to the lower
roof's surface, using rule 1, so the step is watertight. Today's solid trim
only cuts where one roof pokes through another; this adds the "hidden under
a cover" case. The higher roof wins; if both are equal height, the existing
join applies.

**4. Porch framing lines up.** On a porch roof's open edge, one framing
line drives everything:
- The beam's centre sits on the posts' line (the authored columns), or on
  the porch edge when no column is on that edge.
- A closed end's face is flush with the beam's outer face, so beam and fill
  read as one plane from the beam bottom to the rake.
- The rake or eave overhang past that plane gets a boxed soffit back to the
  face: no open step between fascia, fill and beam.
- Beams run to the roof's corner over the corner post and meet the next
  beam there in a butt joint. They do not stop at the porch polygon short
  of the post.
- Gutter ends and downspouts stay on the fascia line. Nothing hangs past
  the fascia corner.
The owner's authored values (posts, overhangs, pitches) are never moved.
Only the generated beam, fill and soffit follow them.

**Not in this build:** a walk-in dormer that opens the parent roof and gives
the room a dormer bay with cheek walls. That is a feature, not this fix.
Filed as an idea if the owner wants it.

## How it is proved

- **Seam probe (new test tool).** An offline Node build of a house runs a ray
  check along every roof edge that lies within 1.5 ft of a wall, gable end
  or other roof. At each sample just above the roof surface, a short
  horizontal ray toward the contact must hit geometry. A miss is a gap,
  reported with building, roof, wall and position. The probe runs on the
  owner export (skips when absent) and on invented fixtures: a bay hip under
  a gable end, a shed against a wall, a dormer on a gable, a patio shed
  over a gable eave.
- **Covered-roof test.** On the patio fixture and the owner export, no part
  of the main roof (skin, soffit, fascia, gutter) lies inside the patio
  shed's plan area past its edge line.
- **Framing test.** On porch fixtures (gable porch, shed patio with closed
  ends, wrap porch) and the owner export: the beam centre is on the post line
  within 1e-3 ft, the closed-end face is coplanar with the beam's outer face,
  beams reach the corner post, and no soffit gap is open between fascia and
  face (seam probe).
- **Dormer test.** On the fixture and the owner export, no dormer triangle
  (any part) lies below the parent's top plane by more than 1e-3 ft.
- Before/after captures of the owner house (front bay, dormer outside and
  from the attic, pool house patio from the front, side and below), looked at by the manager. The pictures shown in chat use
  invented fixtures only.

## Cost

No new shaders, samplers or materials. Carried gable strips join the
existing siding batch and the dormer only loses triangles: 0 new draws,
triangles about flat. Reported on the owner house: draws, triangles,
programs and rebuild time. One lighting rebake per house with a dormer or a
carried end (bake stamp bump). Beam and soffit pieces join the existing trim
batch: 0 new draws.

## Pieces

1. **Roofs meet cleanly** (rules 1 to 3): no see-through gap at the front
   bay, dormers clipped by their roof, the main roof stops at the patio roof.
   The owner can check all three on the house the day it lands.
2. **Porch framing lines up** (rule 4): beams, closed ends, soffits, posts
   and gutters line up on every porch roof. Lands after piece 1 because it
   reuses its seam probe and covered-roof stop.
