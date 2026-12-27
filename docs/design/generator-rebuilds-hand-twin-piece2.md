# Generator rebuilds the hand-built twin: piece 2 (as-built facts and the main-house interior)

Part of `docs/design/generator-rebuilds-hand-twin.md` (same goal, bars and landing rule).

**Where piece 1 left things.** The pool house passes every bar its drawings decide; only its porch fails, because the
drawings show it shallower than it was built. The main house is stuck around 0.5 on interior walls, doors and windows,
and rooms. About three quarters of the missing interior wall length is there but in the wrong place: a generated wall
runs parallel to the real one, 0.75 to 4 ft off. Roof (0.25) and top-floor heights are also short.

**What piece 2 does, in order. Every fix is generic, for anyone's house.**

1. **Clean-up from the last review (free).** Rooms are no longer lost where two walls share a rounded T joint. The
   dense-outline timing check measures against a reference run on the same machine, not a fixed number of
   milliseconds. Plus the small numeric nits and a harmless Windows file-replace error in the build save.
2. **The survey wins where it speaks (free).** When the site survey labels a building's footprint, porch or overhang
   (for example "6.5' PORCH"), those sizes replace the drawn ones, with a note on the piece saying where the number came from.
   The scorer judges placement against the survey body when there is one, as you decided.
3. **Measure from photos (paid, about $1-2).** For porch depth and post count, a new photo read returns only pixel
   points: post bases, the porch edge, and the corners of a door or window whose size the drawings already give. The
   code rectifies the wall plane from those points (vanishing lines), uses the known opening as the ruler, and computes
   feet. The model never guesses a number. A photo measurement replaces a drawn size only when it disagrees by more
   than its own error, and the piece says so.
   *As built:* one opening was not enough on real, stepped porches. The code solves the whole camera from every drawn
   opening a photo shows, then places posts per open porch edge and combines photos that each hide a different post.
4. **Read the dimension strings (paid, about $3-5).** One read per main floor plan returns each printed dimension
   string: its text ("12'-6\"") and the pixel positions of its tick marks. The code turns the ticks into wall lines and
   moves a generated wall onto the line it sits within 4 ft of, when the run of dimensions agrees with the overall
   building size. This targets the walls that are found but placed 0.75-4 ft off. Walls with no dimension stay as read.
5. **Final paid rebuild and scorecard (about $3).** Then land.

**Bars.** Unchanged. If a bar still proves out of reach from these drawings and photos, I bring you the evidence before
anything lands. Later, and not in this piece: top-floor (attic) walls, which no drawing shows, and the main exterior
walls (0.79).

**Spend.** About $25.40 of the $40 cap is spent. This piece needs about $7-10 of paid reads, so it stays under the cap.
Approving this design approves that spend. I still report each paid round.

**Cost to the product.** None at runtime. The new reads run only when a house is generated, adding about $1-3 per
generated house with a survey and photos.

**Pieces.** The build ran long, so it lands in two. First, items 1 and 2: a generated house whose porch depths follow the
printed survey, with placement checked against the survey. Then items 3 to 5: porches also measured from photos, and
interior walls that sit on the printed dimensions.

Item 3 is usable by itself, so it lands before items 4 and 5: porch posts come from the photos.

Proposed replacement for item 4: `generator-rebuilds-hand-twin-interior.md` (a free check against the drawn wall lines).

**Added after the wall check (2026-12-26, owner's go-ahead, no paid reads):** three faults left on the main house, fixed for
any house: stacked stairs with no headroom, a garage door on the wrong wall, and wings whose roof starts at the ground floor
eave. Plan tasks 22 to 24.
