# Generator rebuilds the hand-built twin: roof heights and slopes from photos

Addition to piece 2 (`generator-rebuilds-hand-twin-piece2.md`). Its goal, bars, spending cap and landing rule apply.

**Problem.** Floor plans rarely print a roof slope. Today the model looks at the photos and names a slope and a form for each
part of the roof. That is a guess by eye: ridges can end up several feet off, and one unclear photo can turn a gable into a
hip.

**What changes.** The porch step already solves where each photo was taken from, using the drawn doors and windows as the
ruler. The roof uses the same camera, and again the model marks only pixels.

1. **The read.** For each roof block a photo shows, the model marks what it can see: the two ends of the ridge, the peak of a gable,
   and the eave line. It also marks the doors and windows it recognises, so a house without a porch works too. It gives no feet
   and no slope.
2. **Ridge height.** The drawings place each ridge in plan: along the middle of its block. The code follows the marked pixel to
   that line and reads off the height. A gable peak works the same way, on the wall it stands on.
3. **Slope.** Rise divided by half the block's width, from the eave height the drawings or the height read already give. The marked eave checks
   that height. If the two disagree by more than their error, the piece is flagged and the eave stays.
4. **Form.** Where the marked ridge ends tells a gable from a hip: at the end wall, or set back from it. It replaces the model's opinion
   only when the marks are clear.
5. **When photos disagree.** Each photo carries its own error. Photos that agree are combined, weighted by it. If they disagree, or the
   error is more than about 2.5 ft, today's result stays, with a flag.

6. **One roof over several blocks.** A storey-and-a-half house often has one long gable that starts at the lower eave and holds the upper
   rooms inside it. Today each block gets its own roof from its own wall top, so that gable is split into an upper hip and lower sheds. The
   model reports which blocks one unbroken slope covers and marks that slope's ridge and eave. The code builds one roof only when the
   blocks touch and line up along the ridge, the marked eave measures nearer the lower wall top than the upper one, no photo shows a wall or eave
   between them, and the measured ridge clears the upper rooms. Otherwise the split stays, with a flag. This is usually a bigger gain than
   the heights.

**What wins.** Hand edits first, then a slope printed on the drawings, then the photo measurement, then today's estimate. Neighbouring
ridges that should line up still do. Roof parts no photo shows stay estimated and say so.

**What to expect.** A free test on real photos, with pixels marked by eye, gave ridge heights within 1 to 3 ft of the hand-built
twin. A good angled photo has an error of about 2 ft; a straight-on photo has a much larger one. The roof bar asks for 90% of the surface
within half a foot. **Photos alone will probably not reach that bar.** The gain is the right form and a ridge
within 1 to 3 ft. Where photos and the hand-built twin differ, the report shows both heights side by side and the owner decides which is
right. The hand twin stays as it is unless the owner changes it.

**Cost.** One more paid read per generated house with photos, about $0.25. Two or three rounds to tune it, so under $1 of the
approved spend. Nothing at runtime: no viewer change, no extra draws or triangles.

**Tests.** Invented houses and cameras: gable, hip, shed, cross gable, two blocks at different heights, a hidden ridge end, wrong
opening names, photos that disagree, hand edits, and printed slopes. Then a free replay and a scorecard against the hand-built twin.

**Piece.** It lands by itself, after the porch posts and before the interior walls. When it lands, a newly generated house has its roof heights
and slopes measured from the photos.
