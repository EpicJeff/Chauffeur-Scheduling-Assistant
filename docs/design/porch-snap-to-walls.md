# Add porch: snap to the house, never "overlaps a room"

## The bug

Drawing a porch is refused with "That overlaps a room on this floor." far more
often than a real overlap happens. Two causes:

1. **The save snaps, the check does not (main cause).** Saving draws the porch
   edges as walls, and each corner snaps to any house corner or wall within
   1 ft. The check before that runs on the unsnapped outline. After the save
   it compares the derived room with the drawn outline. A porch whose end
   stops 9 inches short of the house corner snaps to it. The outlines then
   differ, and the save is refused with the overlap message, though nothing
   overlaps.
2. **The drag is not constrained.** Only the press point snaps to the outside
   wall. The far corner is free. Dragging a little into the house, or out past
   an inside corner of an L-shaped house, draws a rectangle that really does
   cross a room. The preview shows it as fine, and the save refuses it.

## The fix

The porch tool behaves like a pro editor's attached-volume tool. The preview
is the result, and an invalid porch cannot be drawn.

**One shared rule, in the client and on the server.** It goes in a new pure
module, `twin/editor/porch_snap.js`. The server's `_porch_outline` mirrors the
same steps.

- **Host wall:** the press snaps to the nearest outside wall within 1 ft
  (as now). It sets the porch's base line and its outward side (the side
  away from the house's rooms).
- **Depth goes outward only.** The drag's distance from the wall, measured
  outward, sets the depth. A drag into the house folds to the outside, so it
  never draws inside. Depth snaps to 1 inch, and the minimum stays 4 ft.
- **Along the wall:** the ends snap to house corners and joints within 1 ft,
  the same reach the save uses. The porch may run past the house corner into
  open ground (a wrap-around start), as today.
- **Stops at rooms.** Where the rectangle would cross a room (an inside corner
  or a neighbouring wing), the free side is clamped to that room's wall line.
  The porch stops flush against it, and that wall snaps like any other.
- **Corners snap before the check.** On the server, every corner snaps to a
  joint or wall within 1 ft (the same rule `_draw` uses), keeping square
  corners, before the size and overlap checks run. The derived room then
  always equals the checked outline, so the false refusal cannot happen.
- **Honest messages.** If a porch still cannot be placed (for example the
  clamp leaves less than 4 by 4 ft), the note says why: "Not enough room for
  a porch here: it needs 4 by 4 feet clear of rooms." The overlap message
  stays for real overlaps only, such as Argyle sending a bad outline.

**Corner-by-corner drawing** (click corners, close on the first) keeps its
current snapping. The server's corner snap removes its false refusals too.

## What the owner can do once it lands

Drag a porch anywhere along an outside wall, including into an inside corner
or flush to the house corner. The outline you see while dragging is the porch
you get, and it always saves.

## Cost

Editor-only geometry on pointer move: one host wall, plus a clamp against the
floor's rooms (a few dozen edges). No render, shader or bake change. A porch
still costs one rebake, as today.

## Tests

- `porch_snap.js` unit tests through node: inward drag folds out, end within
  1 ft of a house corner snaps to it, an inside corner clamps the depth or
  span, wrap past a corner stays allowed, and a too-small clamp gives the reason.
- `test_twin_add_porch_ops.py`: a corner 0.75 ft short of the house corner
  saves (it was refused) with the snapped outline; a real overlap is still
  refused.
- `test_twin_add_porch_live.py`: a real Chromium drag that ends near the
  house corner, and one dragged into the house, both save a porch.
