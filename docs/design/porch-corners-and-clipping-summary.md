# Porch corners and clipped porches (summary)

Full design: `docs/design/porch-corners-and-clipping.md`.

**Piece 1: porch corners.** When it lands you can reshape any porch.
- A selected porch shows a **+** at the quarter points of each open side.
  Tap to add a corner; drag to add it and pull it out into an L or notch.
  Alt-click a corner to remove it. One undo step each; Argyle can do it too.
- Refused: a corner inside a set of stairs, a side under 1 ft, fewer than
  three corners, a crossing outline, stairs that would collide at a new
  inside corner, and a removal whose merged side can't hold its stairs.
- Posts follow today's corner rules.
- Leftovers: the capabilities line calling the demo stair one step (it is
  two), and a missing null guard in the porch card.
- Cost: editor only, no new draws or shaders.

**Piece 2: porches clipped at the house.** When it lands you can drag a
rectangle along the house and get one porch that stops at the walls.
- The porch is your rectangle minus the rooms on that floor. It can run past
  a step in the wall, fill an inside corner, or wrap an outside corner.
  Today's "overlaps a room" refusal goes away.
- The server does the cut, so Argyle gets the same result; the editor
  preview matches it.
- Every part stays at least 4 ft deep; a gap under 1 ft closes onto the wall.
- Roof against one wall or parallel walls: Shed or Gable, as today.
- Wraparound roof (your choice 1): Shed or None. Each side gets its own shed
  sloping away from its wall, at the same pitch and eave height, mitred
  along the corner diagonal so the eaves meet and the planes form a hip.
- Correction to what I said earlier: the roof join code makes a valley, not
  a hip, so the mitre is new work. I spike it first, before the rest.
- Angled walls still need roof None.
- Cost: about +2 draws per wraparound porch at most, no new shaders or
  textures; only a house with a wraparound porch rebakes.

**Not included:** room corners, curved porches, gable wraparounds.

**Estimate:** about 14 h likely, 26 h worst. Codex builds, Claude reviews
(Gemini is out until Dec 8).
