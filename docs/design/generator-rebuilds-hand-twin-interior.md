# Generator rebuilds the hand-built twin: interior walls checked against the drawn lines

**Status: proposal, not approved. The free trial below shows a small gain, so the recommendation is not to build it.**

Would replace item 4 of piece 2 (`generator-rebuilds-hand-twin-piece2.md`), the paid read of dimension strings. Its goal, spending cap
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

**What the free trial showed.** Simulated on the main house's saved reads with a rough line detector, scored by matched wall length (0.488 today
by this measure, 0.494 on the scorecard):

| Change | Interior wall score |
| --- | ---: |
| Move walls up to 1.5 ft onto a drawn one | 0.515 |
| Move walls up to 2.5 ft | 0.523 |
| Move, and remove walls with nothing drawn under them | 0.518 |
| Move, and add long drawn walls that are missing | 0.511 to 0.518 |
| Every hand-built wall that lies on a drawn one, and nothing else | 0.695 |

The gain is about 0.03, not the 0.06 to 0.11 estimated before the trial. The last row is a rough ceiling for any reading of these sheets, paid or free,
so **the 0.80 bar is out of reach from these drawings**. A better detector would move these numbers somewhat.

**The bar.** Approving this also accepts landing this piece below 0.80 on the main house, provided the score rises and the pool house still
passes every bar. The scorecard keeps showing the miss. The roof and porch post bars are separate questions.

**Also included.** The scorer lines the two houses up in half-foot steps, which can leave them about 0.1 ft off. It gets a finer final step.

**Cost.** No paid read for the check, now or per generated house. A few seconds more per floor when a house is generated. No viewer change, no extra draws
or triangles.

**Tests.** Invented plans: clean, faint, skewed and noisy scans, dashed lines, stairs, cabinets, a wall with no ink, a missing wall, a door in a moved wall,
and a wall edited by hand. Then a free replay of the saved reads for both houses, scored against the hand-built twins.

**Piece.** It lands by itself: a newly generated house has interior walls that sit on the drawn ones, and flags on those the drawing does not show.
The final paid rebuild of both houses (about $3, already approved) and the closing scorecard follow it.
