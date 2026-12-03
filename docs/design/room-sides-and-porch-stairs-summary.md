# Room and porch sides, and porch stairs (summary)

Full design: `docs/design/room-sides-and-porch-stairs.md`.

**When this lands you can:**
- Select a room or porch and drag any side straight in or out by a handle at its middle. Posts, doors, windows, wall items and porch stairs on that side move with it. One undo step.
- Select a porch side and add stairs from the porch floor down to the ground. Set the width, the position along the side, rise, run, rails and materials. Slide the stairs along the side and set their width by dragging. They follow later side and corner drags.

- Add a porch corner by tapping or dragging a **+** on an open side; remove one with Alt-click. Same as a yard pad. *(New since approval.)*

**Porch corners (new)**
- Each open side gets a **+** at its two quarter points, so the side bar keeps the middle.
- Tap adds a straight corner; drag adds it and moves it, in one undo step. The existing split step gains a "move the new corner to" value, so Argyle gets it too.
- Alt-click a corner merges its two sides (the existing step). The corner between an open side and the house side can't be removed, so the house wall never moves.
- Refused when a new corner would split a stair, when fewer than three corners would remain, or when stairs would no longer fit the merged side. Posts follow their usual corner rules.
- Editor only: no new draws or shaders.
- Not here: room corners. Clipping a porch drawn across the house is the next build.

**Sides**
- A bar handle sits at the middle of each side of the selected room. On a porch, only the open sides get one; the side against the house does not, so a porch drag never moves the house wall.
- The drag works like a wall drag today: the same snapping, typed value, Shift for no snap, live preview and warnings.
- On release it saves as one "move these corners" step. The server already carries openings, wall items and porch posts along. Neighbouring walls stretch.
- Argyle already has the operation, so it needs no new tool.

**Porch stairs**
- Each porch keeps a list of stairs: position on its outline, width (default 4 ft), rise and run (the same ranges as yard pad stairs), treads, rails and materials.
- New add, change and delete steps are open to hands and Argyle, each one undo step. Stairs on the house side, or overlapping another stair, are refused.
- The flight builder is shared with yard pad stairs; pad stairs are unchanged and tests pin that. The top of the flight is the porch floor; the bottom follows the ground.

**Cost**
- Default materials join the existing batches: 0 new draws. A custom material adds 1 draw.
- No new shaders, samplers or passes. About 300 triangles for a typical 6-step flight.
- Houses without porch stairs keep their bake. Adding stairs rebakes that house once.

**Out of scope:** turning stairs, stairs on room sides, landings, dragging the porch's house side, room corners, clipping at the house (next build).
