# Plan: porch snaps to the house

Design: `docs/design/porch-snap-to-walls.md`.

## Shared rule (client and server)

Units are feet. "Reach" is 1 ft, the same reach `_joint(snap=True)` uses.

- Host wall: the nearest outside wall on the floor within reach of the press
  (exterior, not separator, not ghost).
- Local frame: u runs along the host wall from `from` to `to`. v is the
  outward normal. Outward is the side whose point, 0.25 ft off the press
  projection, lies in no non-ghost room on the floor.
- Depth: |v of the drag|, so an inward drag folds outward. Rounded to 1/12 ft.
- Span: u of the press and u of the drag, each rounded to 1/12 ft.
- Corner snap, per axis: a corner within reach of a floor joint takes that
  joint's coordinate on each axis. Otherwise, a corner within reach of a wall
  (projection strictly inside the wall) takes the projected coordinate. A
  snapped value moves every corner that shares it, so corners stay square.
- Clamp at rooms: clip each non-ghost, non-proposal room polygon to the
  rectangle. If something remains, take the better of two options: (A) depth
  cut to the clipped part's min v, or (B) the far span end (the end away from
  the press) cut to the clipped part's nearest u. "Better" means the larger
  area that still measures at least 4 by 4 ft.
- Reasons: no host gives `Draw the porch against an outside wall.` Drawn
  smaller than 4 by 4 gives `A porch needs at least 4 by 4 feet.` A clamp
  that leaves less than 4 by 4 gives `Not enough room for a porch here: it
  needs 4 by 4 feet clear of rooms.`

## Tasks

1. **Server corner snap** (Codex). `services/twin_model_ops.py`
   `_porch_outline`: the per-axis corner snap runs before the square-corner,
   host, size and overlap checks. Tests go in `tests/test_twin_add_porch_ops.py`.
2. **Client porch rule and drag** (Gemini). New `static/twin/editor/porch_snap.js`
   exports `porchRect(floor, press, drag)`. `floor` is
   `{walls, joints, rooms}` already filtered to the level, using the same
   shapes as draw.js plan walls (`from`, `to`). It returns
   `{polygon, host}` or `{reason}`. `draw.js` porch drag preview and save use
   it. Tests: a new `tests/test_twin_porch_snap_js.py` (node), with
   `tests/test_twin_add_porch_js.py` and `tests/test_twin_add_porch_live.py`
   extended.
3. **Check, bump, capabilities, land** (Claude EM). Live Chromium shots, the
   `system_capabilities.md` entry, the version bump, the final review.
