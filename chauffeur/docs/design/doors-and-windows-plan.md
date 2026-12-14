# Doors and windows: plan

Design: `docs/design/doors-and-windows.md` (approved 2026-12-14).

## Piece 1: fixes on what you have

**Task 1. Models keep their depth (Codex).**
- `static/twin/objects.js` `fitOpening(model, width, height, thickness)`: x and y stretch as now. z scales by `(sx + sy) / 2`, not clamped to `thickness`. The frame's z range is measured from vertices within 6% of the model's left and right x edges (the jambs). The wrapper is offset so that range's centre sits at z = 0, the wall centre. With no jamb vertices, fall back to the bounding-box centre.
- Callers: wall openings in `twin_generator.js` (~2171), porch doors (~4746), and the 5619 caller. Keep the hinge and swing mirroring.
- `static/twin/bake/model_occluders.js` uses `fitOpening`; keep it consistent.
- Tests: `tests/test_twin_objects_js.py` gets a model with a leaf swung 0.8 m out on one side. Expected: the jamb slab is centred at z 0, the leaf sticks out, and depth is not squeezed to the thickness. Also run `tests/test_twin_porch_door_geometry_js.py` and `tests/test_model_parts_pipeline_js.py`.

**Task 2. Openings fit short walls (Codex).**
- The new-opening width becomes `min(default, wallLength)` in `editor/draw.js` (~262), `editor/scene_tools.js` (~592), `editor/library.js` (~283), the server `add_opening` in `services/twin_edit.py` (default width when it is missing), and the agent `house_design` text in `services/agent_tools_v2.py` (~8342). Drop the "too short for a 3 foot" alerts; refuse only a wall shorter than 0.5 ft.
- `at` is clamped to `[width/2, length - width/2]`.
- Geometry: a full-wall opening draws no zero-width wall slivers. Casing is clipped to `[0, length]` on that wall. Check the resize handles, so an opening can be dragged to the full wall.
- Tests: `tests/test_twin_edit.py` gets a 2 ft wall with a door add (width 2, at 1) and a 1.5 ft wall. A JS geometry test checks that the full-wall opening makes no degenerate geometry. Also run `tests/test_house_design_tool.py`.

**Task 3. Glass clear from both sides (Gemini, Chromium).** Reproduce it in the demo house and on a test plan with interior and exterior walls. Look through each pane from both sides. Find the cause (pane reflection clone `kindMat` ~1532, wall cut, room finish or lining over the hole), fix it, and add a live test.

**Task 4. Piece 1 review, looks, land (me).**

## Piece 2: real doors

**Task 5. Door builder (Codex).** New `static/twin/door_leaf.js` `buildDoorLeaf({width, height, style, exterior, tier, hingeLeft, material})`, which returns parts tagged `door`, `pane`, `door_hardware`. Styles as in the design. Exterior or interior comes from `wall.exterior`. A new built-in look `door_hardware` needs a row in both built-in tables, `BUILTIN_NAMES`, and the pinned order in `tests/test_twin_surface_kinds.py`. Schema field `door_style` (kind door). Tests: triangle budget per tier, part tags, and every style builds.

**Task 6. Leaves, alternating swing, card, legacy (Codex).** On doors `panels` means leaves (1 to 4). The swing alternates from `hinge`: a pair meets in the centre, and with 3 leaves the third swings opposite its neighbour. Astragal on pairs. Card labels: "Leaves" on a door, "Units" on a window. `glass: half` reads as `half_lite`. Gate: `tests/test_twin_building_reuse_js.py` (draw pins) and the agent tool test.

**Task 7. Piece 2 looks, cost, review, land (me).**

## Piece 3: real windows

**Task 8. Window types and units (Codex).** New `static/twin/window_unit.js`. Schema `window_type`. `panels` means units. `split: double_hung` maps to the type. Owner uses `panels: 3` on windows today for one opening with three panes across. That must keep drawing as 3 units, each the full height, in the same positions. Add no new upper cap below what saved plans hold. A regression test pins a `panels: 3` window.

**Task 9. Grilles (Codex).** `grille`, `grille_rows`, `grille_cols`.

**Task 10. Piece 3 looks, cost, review, land (me).**

Each landing: bump with `tools/bump_version.py` and add a `system_capabilities.md` entry before the final review.
