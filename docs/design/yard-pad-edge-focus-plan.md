# Plan: yard pad edge focus, and stair top height

Design: `yard-pad-edge-focus.md` (approved 2026-11-30).

## Task 1 — Edge focus (Codex; review Gemini)

Files: `chauffeur/static/twin/editor/terrain_tools.js`, `chauffeur/static/twin/editor/editor.js` (selectPick), editor CSS for the focused row, `chauffeur/tests/test_twin_terrain_tools_js.py`, and a new `chauffeur/tests/test_twin_pad_edge_pick_js.py`.

- Exported pure helper `padEdgeOfHit(hit)` → `{id, edge, part} | null`. It reads the merged mesh's `snapRanges` at `hit.faceIndex`, the same way `contextSurfaceForHit` does: `kind === 'retaining_wall'` and part `edge:N:<face|cap|riser|tread|rail>`.
- `padHits(x, y)` also raycasts the `view.groups.site` objects with `userData.yardPart === 'retaining_walls'` and returns `{kind:'terraces', id, edge, distance, point}`. Hidden or unpickable pads are skipped.
- `choose(kind, id, {edge} = {})`. `focusedEdge` is held beside `chosen` and is part of the card signature.
- `selectPick` in `editor.js` passes `hit.edge`.
- `pointerUp`: a vertex gesture that didn't move, isn't an insert and isn't a remove sets `focusedEdge = index` and saves nothing.
- Card: each edge goes in a `<details data-edge=N>` with the summary `Edge N · …`. Only the focused one is open, it carries `aria-current="true"` with the accent style, and it scrolls into view. Toggling a row by hand moves the focus.
- Overlay: the focused edge is drawn as a second line in the accent colour, and its two corner handles are accented.

## Task 2 — Stair top height (Gemini; review Codex)

Files: `chauffeur/static/twin/pad_edge_geometry.js`, `chauffeur/static/twin/twin_yard.js` (bake key), `chauffeur/services/twin_terrain.py`, `chauffeur/services/agent_tools_v2.py` (one phrase), `terrain_tools.js` (the field inside the Task 1 edge row), and tests `test_twin_terrain.py`, `test_twin_yard_material_slots_js.py` and `test_twin_terrain_tools_js.py`.

- `stair.above_in`: optional, 0–36. When it's absent, the stair is Auto.
- A pure exported helper `stairTopLift(plan, pad, edgeIndex)` → `{inches, source}` gives the Auto lift. It looks for hardscape that touches the stair's top edge. A slab top sits at elevation + 0.3 ft, pavers at elevation + 0.55 ft. With no match the lift is 0.
- The flight's top = `pad.height + lift`. The step count, footing and railing all come from the new top.
- The bake key includes `above_in`, plus the touching hardscape for Auto stairs.

## Then

1. I check it myself: the named tests, plus browser shots on a demo yard (default overview, pad focus, stair-meets-patio close-up).
2. Bump the version, add the `system_capabilities.md` entry, final review, then land.
