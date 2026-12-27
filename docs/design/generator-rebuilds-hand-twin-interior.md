# Generator rebuilds the hand-built twin: interior walls checked against the drawn lines

**Status: approved by the owner on 2026-12-23 ("walls first"), to be built in this build.**

**Yardstick.** Where the drawings show a wall, the drawing is right. The hand-built twin's interior walls were placed quickly and are
approximate, so this piece is judged against walls traced from the sheets. The scorecard tool still compares with the hand-built twin.

Replaces item 4 of piece 2 (`generator-rebuilds-hand-twin-piece2.md`), the paid read of dimension strings. Its goal, spending cap
and landing rule apply.

**Why change it.** A free comparison of the main house's generated walls, its hand-built walls and the plan sheets showed:

- Where a generated wall stands on a drawn wall, it is usually within a few inches. Few walls sit 0.75 to 2.5 ft off the drawn line, and
  that is the error dimension strings would fix.
- The real faults are generated walls with no drawn wall under them, and drawn walls that were never generated.
- The hand-built house differs from its drawings in many places: walls 0.8 to 2.5 ft away from the drawn ones, and long upstairs walls
  where the sheet shows none. No reading of the drawings can recover those.

So a dimension read would cost about $3-5 and mostly correct walls that are already right.

**What changes.** After the plan is read, code checks every interior wall against the plan image itself. No model call.

1. **Find drawn walls.** The code finds pairs of parallel wall lines, and solid filled walls, at the plan's own scale. Dashed lines,
   dimension lines, stairs, cabinets and text are left out.
2. **Move.** A wall just off a drawn one moves onto it, with the doors in it and the rooms beside it.
3. **Question.** A wall with nothing drawn under it is flagged for you to check. It is not deleted, because a faint scan can hide a real wall.
   It is removed only when the same room lies on both sides and the drawing is clear there.
4. **Missing walls.** A long drawn wall with no generated wall on it is added when both of its ends meet other walls. Otherwise it is flagged.
5. **Unclear sheets.** When too few of the walls match the lines found, the check changes nothing and says so.

**What wins.** Walls you edited or placed are never moved, removed or replaced. Exterior walls are not touched.

**What the free trial showed.** Main house, latest rebuild, floors 1 and 2, matched wall length within 0.75 ft of the traced drawing. The attic
has no sheet, and diagonal walls are left out. The line detector used was a rough one that missed about a fifth of the drawn walls.

| Change | Interior wall score |
| --- | ---: |
| Latest rebuild, no check | 0.801 |
| Move walls up to 2.5 ft | 0.836 |
| Move up to 1.5 ft, and add long drawn walls that are missing | 0.833 |
| The same, and remove walls with nothing drawn under them | 0.842 |
| The hand-built twin, for comparison | 0.705 |

**The bar.** 0.80 against the drawings, already just met. This piece lands when the score rises, neither floor gets worse, and the pool house
still passes every bar it passes today. The roof, porch post and other bars are separate questions.

**Cost.** No paid read for the check, now or per generated house. A few seconds more per floor when a house is generated. No viewer change, no extra draws
or triangles.

**Tests.** Invented plans: clean, faint, skewed and noisy scans, dashed lines, stairs, cabinets, a wall with no ink, a missing wall, a door in a moved wall,
and a wall edited by hand. Then a free replay of the saved reads for both houses, scored against the traced drawings
and on the scorecard.

**Piece.** It lands by itself: a newly generated house has interior walls that sit on the drawn ones, and flags on those the drawing does not show.
The closing scorecard follows it, from saved reads.
