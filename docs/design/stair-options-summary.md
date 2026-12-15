# More options for stairs: summary

Full design: [stair-options.md](stair-options.md)

Three pieces, each landing on its own.

## 1. Closed stairs and stacked flights

- New style **Closed**: treads with nosing, risers, closed stringers, a sloped finished
  underside, hollow inside (closet-ready). Solid and Open stay as they are.
- New **Opening above: Head clearance**: the floor above is cut only where the flight
  needs 6 ft 8 in of head room, so a flight's foot sits under real floor.
- Flights stack floor over floor: the upper flight's underside is the ceiling the lower
  flight sees. Refused: a solid flight over another flight's opening, or a foot over an
  opening. The card shows head clearance and warns under 6 ft 8 in.
- Existing stairs do not change until you change them. New stairs default to Closed and
  Head clearance.
- Cost: +1 draw (riser material), about 360 triangles per flight, no new shaders or
  textures, no rebake except houses whose stairs change.

## 2. Railings

- Each side reads the real walls: a **handrail on brackets** where a wall runs beside the
  flight, a **balustrade with newel posts** where the side is open. A wall that stops
  partway down hands over to the railing there. Each side can be forced to wall,
  railing or none.
- Looks: Wood spindles, Metal spindles, Knee wall with cap, and today's Simple posts
  (kept, and still what existing stairs show).
- Optional guard around the open edges of the opening upstairs.
- Handrail, spindles and newel each take their own material.
- Cost: balusters pre-merged, at most 3 shared draws per building, about 500 triangles
  for a typical flight. No new shaders or textures.

## 3. Landings: L and U stairs

- Draw by clicking the foot, each turn, then double-click the head; turns snap to 90
  degrees. Shape: Straight / L / U, landings draggable.
- Openings, closed undersides, railings and first-person walking all follow the turns.
- Not included: winders, curved or spiral stairs, glass or cable railings, turned
  spindles.

## Who builds it

Codex implements, test first; Gemini reviews; I check every look in the views you use and
show you before and after.
