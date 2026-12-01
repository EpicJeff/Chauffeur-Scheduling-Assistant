# Yard pad edge focus, and stair top height

## A. Edge focus

1. **Click a pad wall or stair → selects that pad, with that edge focused.** Face, cap, risers, treads and railing all count, whether or not the pad was selected. Hidden or locked pads stay unclickable.
2. **Click a corner of the selected pad → focuses the edge that starts there** (edge N runs from corner N to N+1, matching the card). Only a click with no movement counts. Drag still reshapes the pad, Alt-click still removes the corner, `+` still inserts one.
3. **Card.** Each edge becomes a collapsible row headed `Edge 3 · Wall, cap, railing`. The focused row opens, gets the selection accent and scrolls into view. The other rows close. A body or Scene-list pick opens none. Every field stays; only the grouping is new. Opening a row by hand moves the focus to it.
4. **View.** The focused edge draws in the selection accent, thicker, in the editor outline. It's an overlay, so it adds no draws and doesn't touch the bake.

**How:** pad edge meshes are merged, but their snap ranges already carry `pieceId` and `part:'edge:N:<part>'` (the lookup `contextSurfaceForHit` uses). A new source raycasts the yard `retaining_walls` objects and returns `{kind:'terraces', id, edge:N, distance}` into the shared picker beside `padHits`, so ray distance still decides against the house or a tree. `selectPick` passes `edge` to `terrain.choose`. A corner click that never moved sets `focusedEdge` and saves nothing. Edge rows are `<details data-edge=N>`, the fixture-row pattern.

## B. Stair top height (folded-in idea)

A patio on a pad sits 3.6 in above it (pavers 6.6 in), so the stair's top step ends below the patio.

- New stair field **Top above pad (in)**, 0–36, beside Step height. It works like the wall's Above ground.
- **Default is Auto:** if hardscape touches the stair's top edge, the top step meets its surface. Otherwise the step stays flush, as today. The card shows the result, e.g. `Auto · 3.6 in (patio)`. Typing a number overrides Auto; **Auto** puts it back.
- The flight is recomputed from the new top: the extra height may add a step, and the railing follows.
- Data: `stair.above_in` is optional; absent means Auto. The server validates 0–36, and Argyle's `update_pad` takes it.
- The bake key for pad edges adds `above_in` and, for Auto stairs, the touching hardscape's outline and height. A patio edit then rebuilds that stair, and nothing else.
- **Existing stairs that meet a patio will lift on the next rebake.** That is the fix, but it is a visible change to your yard.

## Cost

The edge pick is one raycast on click. Auto adds one 2D overlap test per stair at build time. The view adds one overlay line, and a lifted stair may gain a step. No shader or texture change.

## Tests

- Edge pick: a wall range and a stair-tread range each resolve to pad id and edge.
- Terrain tools: `choose` with an edge opens only that row. A no-move corner click focuses without saving; a drag still saves.
- Stair geometry: Auto with a touching patio puts the top tread at the patio surface. A manual value wins, and no hardscape means flush. The step count follows the new drop.
- Server: `above_in` range and default.
- Browser on a demo yard: default overview, pad focus, close-up of a stair meeting a patio, before/after.

## Not in this build

- Clicking the pad top near an edge does not focus that edge.
- Building (indoor) stairs.
- Walls don't auto-match hardscape.
