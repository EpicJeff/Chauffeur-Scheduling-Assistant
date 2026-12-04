# Wall tops and covered patio: revision for approval

Full design: `wall-tops-and-covered-patio.md`. The wall tops and roof cut you
approved are unchanged. This revision adds two things you raised.

## 1. Flat ceilings stay under the roof (your earlier bug)

A flat ceiling is the lower of its flat line and the underside of the roof
actually over it. Where the roof comes down it follows the slope, like an
attic room. No part sits above the roof, and on a top floor nothing is drawn
outside the roof. This time the cause is found on your house's export first,
and a test on your house's export keeps it fixed.

## 2. Porch beams and gable ends (replaces "closed ends")

**Porch beam, automatic like posts.** Every roof edge over an open porch side
gets a beam with trim, 0.5 ft wide by 0.75 ft deep, with its top at the porch
ceiling. It runs post to post, or wall to post, all the way round the open
edges. The rake and eave fascia come down to meet it, which closes the gap on
the front porch gable. The porch card gets a **Beam** switch, on by default.

**Gable end, set per rake end on the roof card (Argyle too):**
- **Open:** today's look, with the beam.
- **Closed:** a sided wall on the beam up to the roof, in the house wall plane
  when one lines up within 1 ft. For the pool house patio ends.
- **Closed with roof across:** Closed, plus a small roof across the gable's
  base, full width. It fills the overhang and never sticks out past it: wall
  out to the rake fascia, low edge on the eave line, main roof pitch and
  material, so it sits flush with the rest of the roof. You can also use it on a gable over a wall, like your front
  porch and upper centre gables.

Nothing but the beam is added on its own.

## Cost and time

No new shaders or textures. Beams, end walls and small roofs join the
existing trim, siding and roof batches: +0 to 4 draws on your house. One
rebake. Time goes up to about 12 hours likely, 20 at worst.
