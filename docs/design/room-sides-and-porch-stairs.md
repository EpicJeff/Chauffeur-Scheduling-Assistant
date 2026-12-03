# Room and porch side handles, and porch stairs

Hub items: `drag-side-of-porch`, `add-porch-stairs`. One build.

## What the owner can do when this lands

- Select a room or porch and drag any side straight in or out by its middle handle. Corners on that side move together, so the side stays straight. Posts, doors, windows, wall items and porch stairs on that side go with it. One undo step.
- Select a porch side and add stairs from the porch floor down to the ground. Choose width, position along the side, rise and run, rails and materials. Move the stairs along the side by dragging them. Stairs follow later side and corner drags.
- Porch corners (Part 3) moved to the next build, with clipping at the house (owner, 2026-12-03).

## Part 1: side handles

**Today.** A selected room or porch has corner handles and a centre (move-all) handle (`editor/handles.js` `descriptors`). A wall drags straight only when the wall itself is selected. A porch's edges are `separator` walls, which you can't see or pick, so a porch can only be reshaped one corner at a time.

**New handle.** A `room_side` handle sits at the midpoint of each edge of the selected room's polygon, at floor height. It is drawn as a short bar along the edge, unlike the round corner dots. Corner handles still win a tie, as today.

- **Rooms:** every side gets a handle.
- **Porches:** only the open sides get one. A porch edge that runs along a non-separator building wall (collinear overlap of more than 0.5 ft) gets no handle, so a porch drag never moves the house wall. The house side still moves corner by corner, as now.
- Ghost and proposal rooms get no side handles, the same as corners.

**Drag.** This extends the existing wall-drag path (`editor/drag.js`, `editor/local_ops.js`), so snapping, typed values, Shift for no snap, the live preview, the problem advisory and the release flow are the same as for a wall:

- `moveGesture` takes a new selection kind, `side` (`{room, edge}`). The joints it moves are the edge's two corner joints plus every joint of the room cycle lying on that edge segment (T-joints). Its normal is the edge normal, so the drag has one degree of freedom, like a wall.
- On release it sends one `move_joints` op with every moved joint at `at + by`. The server already promotes crossings, moves the walls, re-derives the rooms, carries hosted pieces along (`hosts.follow`) and carries porch posts (`twin_porch_posts.follow_posts`). Neighbouring walls stretch. A side that is part of a longer wall jogs, because only this room's side moves; that is the point of a side drag.
- Room focus, selection and the card stay on the room after the drag.

**Attached things.**

| Thing | How it follows |
|---|---|
| Openings and wall items | Existing host follow |
| Porch posts | Existing `follow_posts` |
| Porch roof and foundation | Re-derived from the polygon |
| Porch stairs (part 2) | Ride the side with the posts: the same transport rule in `follow_posts` and its local twin `followLocalPosts` |

**Argyle.** No new op. Argyle already has `move_joints`, and its tool text gains one line saying a side drag is `move_joints` on that side's corners.

## Part 2: porch stairs

**Model.** `porches_detail[].stairs`, a list of:

`{id: "pstair:<porch>:<n>", at: [x, y], width_ft: 4, riser_in: 7, tread_in: 11, treads: true, rail?: {style, height_in, materials}, materials?: {riser, tread}}`

`at` is the middle of the stair's top edge, on the porch outline. Ranges are the yard pad stair's: riser 4-8 in, tread 9-24 in, rail pickets/cable/panel 24-48 in, plus width 2 ft up to the side's length. On read, the stair attaches to the outline edge nearest `at`. A stair more than 1 ft from any open edge is flagged, the same as a lost host.

**Ops**, in a new `services/twin_porch_stairs.py` mirroring `twin_porch_posts.py`, through the same ops path, undo and Argyle ops list:

- `add_porch_stair {building, porch, at?, width_ft?}`: the default `at` is the middle of the longest open side.
- `update_porch_stair {building, porch, stair, ...fields}`
- `delete_porch_stair {building, porch, stair}`

Refused on a ghost or proposal porch, on the house side, and when the stair overlaps another stair on the porch. Not refused when the porch sits on grade: the flight is just one short step.

**Geometry.** Factor the flight builder out of `pad_edge_geometry.buildPadEdge` into a shared `stairFlight(plan, frame, top, stair, emit)`, where `frame = {a, axis, out, length}`. Pad stairs call it unchanged (their tests pin this). A porch stair calls it with:

- a frame of `width_ft` centred on `at`, facing out from the porch;
- top = porch floor (level elevation plus `floor_offset_ft`) in world height;
- the ground sampled under the run, as for pads.

The stairs are emitted with the porch foundation pieces, in the generator's existing porch block. They are pickable as `porch_stair` (`parentPieceId` = porch, like posts).

**Editor.**

- Clicking a porch side's handle without moving it selects that side. The porch card then shows a **Stairs** section for that side: **Add stairs**, or the side's stairs with Width, Rise, Run, Treads, Rails and the two material slot rows. It reuses `stair_shelf`/pad-stair field builders where the field is the same.
- Clicking a stair selects it, with the same card and Delete.
- A selected stair has a middle handle that slides it along its side, snapped to 1 in and clamped to the side. Its two end handles change the width.
- The Scene tree lists stairs under their porch, like posts.

**Cost budget.**

- Default materials: the risers and treads join the existing porch foundation and patio material batches, so 0 new draws.
- A stair with its own material slot adds 1 draw per distinct material.
- No new shader programs, no samplers (16-unit budget untouched), no new passes.
- Triangles: 24 per step box (a 3 ft porch about 6 steps, about 300 triangles with treads).
- A house without porch stairs keeps its bake key. Adding a stair rebakes that house once.
- Side drag: editor-only work on pointer move (the existing wall-drag preview). No render or bake change beyond the moved geometry.

## Part 3: add and remove porch corners (owner ask, folded in 2026-12-03)

**Moved to the next build** (owner, 2026-12-03), together with clipping the porch at the house walls. Kept here as that build's starting point.

**Today.** A porch's corners can be dragged one at a time, but a porch can't gain or lose a corner, so an L-shaped or notched porch must be drawn that way from the start. Pads already do this: tap or drag a **+** to add a corner, Alt-click a corner to remove it.

**Add.** A selected porch shows a **+** at each quarter point of each open side (two per side), so the side bar keeps the middle. Sides under 4 ft get no **+**.

- Tap a **+**: a corner is added there. The side stays straight until you drag it.
- Drag a **+**: the corner is added and follows the pointer, with the same snapping, typed value and Shift as a corner drag.
- Either way it saves as one step: `split_wall` gains an optional `to: [x, y]` that moves the new joint after the split. The server already carries hosts and posts on a joint move. Argyle gets `to` through the same op.
- Refused when the new corner would land inside a stair's span ("Move or narrow the stairs first"), or would leave a side under 1 ft (the existing split rule).

**Remove.** Alt-click a porch corner to remove it. This is the existing `delete` of a joint, which merges the two sides. It already refuses a bent corner between an open side and the house side (different wall kinds), so the house wall never moves.

- Also refused when fewer than three corners would remain, or the outline would cross itself.
- Stairs on either merged side move to the nearest point on the new side. If one would then run off the side or overlap another, the removal is refused with that reason.

**Posts.** A porch's posts follow their existing rules. A new outside corner gets a corner post like any drawn corner, and a removed corner's derived post goes with it. A hand-placed post stays where it is and is flagged if it ends up off the outline, as today.

**Card.** The porch card's hint line gains "Tap + to add a corner. Alt-click a corner to remove it," matching the pad card.

**Cost.** Editor only. A changed outline rebuilds that porch like any corner drag. No new draws, programs or samplers.

**Not in this build.** Corners on rooms (rooms have interior walls and T-joints; this can follow on its own). Clipping the porch draw at the house walls is the next build, with its own design.

## Out of scope

- Adding or removing room corners.
- Clipping a porch drawn across the house (next build).
- Curved or turning stairs.
- Stairs on room sides, or stairs from a deck to a pad.
- Landing pads at the foot of a flight.
- Dragging the house side of a porch (that is a house wall move).

## Tests

- **JS (node):** side handle descriptors (room has all sides, porch has open sides only); `moveGesture` side joints including T-joints; the release op; `stairFlight` parity with the old pad output; porch stair frame and attach.
- **Python:** porch stair ops (add, update, delete, refusals, undo); stairs and posts follow a side `move_joints`.
- **Python (corners):** `split_wall` with `to` is one step and moves the new joint; refusals inside a stair span; joint delete carries stairs to the merged side or refuses; posts at an added and a removed corner.
- **Live (Chromium):** drag a porch open side 3 ft: posts follow, the outline stays square, one undo step. Drag a room side. Add stairs on a porch side, slide them, then drag the side: the stairs follow. Drag a **+** out 4 ft to make an L-shaped porch, then Alt-click that corner away; each is one undo step.
- **Look:** default overview, porch focus and a stair close-up, before and after. Measured draws, triangles and programs after settle.
