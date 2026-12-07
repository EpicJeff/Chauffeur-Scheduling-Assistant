# Porch corners, and porches clipped at the house walls

Hub item: `porch-corners-and-porch-clipping-at-the-house-walls`. Starts from
Part 3 of `room-sides-and-porch-stairs.md` (moved here 2026-12-03) and the
owner's ask that a porch dragged across the house just stops at the walls.
Owner call 2026-12-06: a porch that wraps an outside corner gets two sheds
meeting in a hip.

## Pieces

1. **Porch corners** (plus two leftovers). When it lands you can reshape any
   porch: add a corner on an open side, pull it out into an L or a notch, and
   remove corners.
2. **Clipped porches with wraparound roofs.** When it lands you can drag a
   rectangle along the house, across steps in the wall and around outside
   corners, and get one porch that stops at the walls, with a hipped
   wraparound shed where it turns a corner. The "overlaps a room" refusal is
   gone.

## Piece 1: porch corners

As in Part 3 of `room-sides-and-porch-stairs.md`, unchanged except the
stair rule at inside corners:

- **Add.** A selected porch shows a **+** at each quarter point of each open
  side (sides under 4 ft get none); the side bar keeps the middle. Tap adds a
  corner on the straight side. Drag adds it and follows the pointer with the
  corner drag's snapping, typed value and Shift. One step either way:
  `split_wall` gains optional `to: [x, y]`, moving the new joint after the
  split (hosts and posts follow as on any joint move). Argyle gets `to`
  through the same op.
- **Remove.** Alt-click a porch corner: the existing joint `delete`. It
  already refuses the corner between an open side and the house side.
- **Refusals.** A new corner inside a stair's span ("Move or narrow the
  stairs first"); a side under 1 ft; fewer than three corners; a crossing
  outline; stairs on two sides of a new inside corner whose flights would
  overlap in plan (checked on the flight footprints, both for add/drag and
  for any later corner or side move); a removal whose merged side can't hold
  its stairs (stairs move to the nearest point on the merged side, else
  refuse with the reason).
- **Posts** follow existing rules: a new outside corner gets a corner post, a
  removed corner's derived post goes, hand-placed posts stay and flag if off
  the outline.
- **Card hint:** "Tap + to add a corner. Alt-click a corner to remove it."
- **Leftovers:** `system_capabilities.md` porch stairs Cost line says the
  demo patio stair is one 6 in step; it is two steps (24 tris each). The
  porch-side Delete note in `editor/cards.js` reads
  `host.querySelector('[role="status"]').textContent` without `?.`.

Cost: editor only; a changed outline rebuilds that porch like a corner drag.
No new draws, programs, samplers or passes.

## Piece 2: clipped porches

**Rule (one rule, server and editor).** The dragged rectangle is laid out in
the frame of the wall you press on (as today). The porch is the rectangle
minus every settled room on that level (ghosts and proposals ignored), then
corner-snapped with the existing shared snap (1 ft reach, repeat until
still). If the cut leaves several pieces, the piece touching the pressed wall
is kept. It must touch at least one outside wall. It replaces today's
`clampAtRooms` shrink and the server's "That overlaps a room on this floor."

- **Sizes.** Every part must be at least 4 ft deep and 4 ft long; a sliver
  thinner than 1 ft between the rectangle and a wall closes onto the wall
  (the snap), anything between 1 and 4 ft refuses with "Leave at least 4 ft
  of porch here, or end the drag at the wall."
- **Server owns it.** `add_porch` clips whatever polygon it is given, so
  Argyle can send a rough rectangle. `porch_snap.js` mirrors it for the live
  preview; the existing parity test grows the clip cases (step in the wall,
  inside corner, outside corner, U around a bay, two pieces).
- **Walls.** Every porch edge that lies on an outside wall is a house side
  (no side bar, no stairs, no corner removal there); the others are open
  sides. Separators are drawn on the porch outline as today.
- **Angled walls.** A clipped outline with a non-square corner still needs
  roof None (today's message).

**Roof.**

- **One wall, or several parallel walls** (a step in the facade, an inside
  corner): today's shed or gable, sloping away from the wall you pressed.
  Concave outlines already split into rectangles sharing one shed plane.
- **Wraparound** (the porch touches walls on both axes): Shed or None.
  Gable on a wraparound refuses: "A porch that turns a corner takes a Shed or
  no roof." Each leg gets its own shed, sloping away from its wall, same
  eave height and pitches chosen for the same wall-line height (pitch times
  leg depth is constant), each covering its leg including the corner
  square. Steeper legs use proportionally shorter eave overhangs, with the
  adjoining rake using the same corner offset, so the extended eaves also
  share a height and meet. Where two legs overlap at an outside corner they are mitred along
  the diagonal from the house corner to the porch corner: each keeps the part
  on its own side, so the eaves meet at the corner and the two planes meet in
  a hip line. Nothing stored: the mitre is derived at draw time, like roof
  joins' grown edges. Eave fascia and gutters meet at the mitre; the hip is
  the mitre line between the two leg planes; there is no cap piece.
- Note: roof joins' trim keeps the higher roof, which makes a valley, not a
  hip; the mitre is new work in `twin_roof.js`, checked first in a spike.
  An inside-corner overlap (legs meeting in a valley) uses the existing trim.

**Posts and stairs** on a clipped porch follow the piece-1 rules.

**Cost.** One extra roof section per extra leg: about +2 draws per wraparound
porch where the leg needs its own fascia/gutter batch, 0 where it batches
with the porch roof. No new programs, samplers or passes. Triangles: the mitre
cuts existing quads. Houses without wraparound porches keep their bake key; a
wraparound porch rebakes its house once.

## Out of scope

Room corners; curved porches; gable or hip-roof wraparounds; clipping
against walls on other floors; dragging a porch's house side.

## Tests

- **JS (node):** + descriptors and quarter points; tap and drag of a +; clip
  cases mirrored with the server (parity corpus); mitre geometry (diagonal,
  eave heights equal at the corner, no overlap, no gap).
- **Python:** `split_wall` with `to` is one step; corner refusals incl. the
  inside-corner stair overlap; joint delete carries or refuses stairs;
  `add_porch` clip cases; wraparound makes one shed per leg; gable refusal.
- **Live (Chromium):** drag a + out 4 ft into an L, Alt-click it away, one
  undo each; drag a rectangle across a step in the wall, and around an
  outside corner.
- **Look:** default overview, porch focus, the wraparound hip close-up,
  before and after, with draws, triangles and programs after settle.
