# Roofs clip what is under them; dormers open into rooms

Build 40f5b4. Three owner reports: porch posts through the roof, odd geometry
at a roof corner (a dormer cheek), and dormers that should open into the room
below. Reproduced on the owner's export (2026-12-15) with
`tools/house_capture.py` views `front-porch-roofs` and `dormer-cheek-east`.

## What is wrong (causes)

- **Posts through roofs.** A porch post's top is one sample of the lowest
  roof above its centre (`columnResult` → `topAt` in `twin_generator.js`),
  minus the roof thickness. A 1 ft post near the eave of an 8/12 porch gable
  drops 0.33 ft across its outer half, more than the tuck, so its outer edge
  pokes through the shingles. Where no roof covers the centre, the top falls
  back to the ground storey's ceiling, which can sit above a nearby roof.
  Owner house: both front-porch gable posts show white slivers through the
  roof at the eaves.
- **Dormer corner flap.** The dormer's cheek is trimmed against its parent
  roof only. Where the dormer face sits at the parent's eave line, the cheek's
  front-bottom corner hangs below the parent roof's edge and over the lower
  front roof, leaving a sliver of siding outside the roofs.
- **Dormers are outside-only.** By design (roof-gaps-and-dormers.md, "not in
  this build"), a dormer is clipped by its parent roof and the rooms below are
  drawn as if it were not there: the parent roof and the room's ceiling stay
  closed under it.

## The rule (owner, 2026-12-15)

A roof is a solid. **Nothing under a roof is drawn above that roof's
underside, and nothing standing on a roof is drawn below its top surface**,
whatever height the piece was given. Exempt: pieces meant to pass through a
roof (chimneys, flues and vents, and a dormer's own walls above its parent).
This holds no matter how a piece got its height (centre sample, stored height,
generated), so it also covers cases nobody has reported yet.

## Fix

**1. Roof clip pass.** One shared clipper in the roof module, given a
building's final (trimmed, joined) roof sections, cuts triangles against the
roof solids:
- *Under a roof* (posts, porch beams and screens, wall siding and trim whose
  base is below that roof): keep only what is below the roof's underside. A
  post becomes a prism cut by each roof face over its footprint, so on a hip or
  at an eave its top follows the slope, not one point.
- *Standing on a roof* (dormer cheeks and fronts, upper walls on a lower roof):
  keep only what is above the top surface of the roof they stand on.
- Same clipper family as today's dormer clip (`createSectionClipper`,
  `clipTrianglesAboveSections`), so no second way to do it. Stored data is
  untouched: posts keep their positions and sizes; only drawn geometry changes.
- Picking, bounds and the post's selection box follow the clipped shape.

**2. Dormers open into the room.** For each dormer:
- The parent roof gets an opening inside the dormer's walls (roof skin,
  underside and trim), so the dormer's inside is reachable from below.
- The room under it has its ceiling opened over the same area. The opening's
  sides are the dormer's cheeks and front, drawn inside as interior wall with
  the room's wall finish, down to the room's ceiling line. The dormer roof's
  underside is the ceiling inside the dormer, with the room's ceiling finish.
- Flat ceilings (owner, 2026-12-15): a dormer opens into a room only on the
  slanted part of its ceiling, below the room's set ceiling height. The room's
  ceiling is the lower of its set height and the roof underside with the
  dormer opened. A dormer wholly above a flat ceiling leaves that ceiling
  whole and opens into the attic above it. A dormer that crosses the ceiling
  height is a modelling mistake; it is capped at the set height, nothing more.
- A dormer over an attic (no room below at that height) opens into the attic
  the same way, so nothing is drawn as a closed box.
- Dormer windows and doors show from inside as they do on any wall.
- The viewer's cutaways, level hiding and the editor's selection treat the
  dormer interior as part of the room below.

No new setting: a real dormer is open to the space below. If you later want a
closed (false) dormer, it becomes a per-dormer switch.

## Proof

- **Through-roof probe**, run on the owner export and invented houses (porch
  under a gable, a hip and a shed; post at an eave, hip and valley; dormer at
  the eave line, mid-slope and across a hip; upper wall on a lower roof): casts
  vertical rays over every roof face and reports any post, wall or trim
  triangle above the underside or poking below a standing roof. Zero hits.
- **Dormer interior test**: every dormer opens a hole in its parent roof and
  the room's ceiling, the interior faces close the opening with no gaps (seam
  probe from roof-gaps-and-dormers), and no exterior face shows inside.
- Before/after captures: owner house front porch, dormer cheek, dormer from
  inside the upper room and from the street. Pictures shown in chat use the
  invented houses only.
- Tests run through the real generator in node, not source greps.

## Cost

No new shaders, samplers, textures or draws: clipped triangles stay in their
batches, dormer interiors join the existing interior wall and ceiling batches.
Triangles about flat (posts and cheeks lose a few, a dormer interior adds a few
dozen). Clip cost is bounded by roof faces over each piece's footprint;
rebuild time is reported before and after on the owner house. One lighting
rebake per house with a dormer.

## Pieces

1. **Roofs clip what is under them.** Posts follow the roof slope and stop
   under it; the dormer corner flap and any wall hanging below a roof are gone.
   You can look at any porch or roof corner and see clean joins.
2. **Dormers open into rooms.** Stand in the room under a dormer and see up
   into it: cheeks, sloped ceiling, its windows.

## Split

Codex implements both pieces test-first (geometry integration). Gemini reviews
each. I write the shared clipper's interface and probe first, check the looks
myself and show before/after.
