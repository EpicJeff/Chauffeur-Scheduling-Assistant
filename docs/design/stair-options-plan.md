# More options for stairs: plan

Design: [stair-options.md](stair-options.md). Paths below are under `chauffeur/`.
Codex implements every task; Gemini reviews (Claude review job if Gemini is out).

## Piece 1: closed stairs and stacked flights

### Task 1: Closed body style (Codex)
- `static/twin/twin_stairs.js` `stairGeometry(s, elevation, box)`: `style: 'closed'` emits
  parts `tread` (kind `stair_tread`), `riser` and `stringer` (kind `stair_riser`),
  `underside` (kind `ceiling`). Solid and open bytes unchanged (existing byte test).
  Treads 1/12 ft thick, 1/12 ft nosing past the riser face; risers 1/16 ft; stringers and
  underside 11 in deep square to the pitch; underside from where it meets the floor to the
  head. Closed boxes, outward normals, physical UVs from `box` where boxes are used.
- `static/twin/surface_kinds.js`: new kind `stair_riser`, label `Stair risers`, scope
  building, item `stair`, fallback role the interior trim/paint role the generator already
  uses for interior trim (check `interior_wall`). Keep the Python mirror of surface kinds
  in step if one exists (grep `stair_rail` under `services/`).
- `twin_generator.js` stair loop (~5953): `kindMat`/`kindRef` already take the part kind;
  `ceiling` kind must use the building's ceiling material.
- `editor/library.js` labels: `stair_riser: 'Risers'`; parts list shows it only for closed.
- Rules: `services/twin_model_ops.py` `_more` and `editor/local_ops.js` accept `closed`;
  message `Choose solid, closed or open stairs.`. New stairs (`add_stair` server default,
  `editor/draw.js` draft) default to `closed`.
- Shelf `editor/stair_shelf.js`: Style choices Closed / Solid / Open.
- Tests first: extend `tests/test_twin_stairs_js.py` (closed part counts, nosing inset,
  underside plane below every nosing by 11 in square to pitch, closed boxes face out, solid
  and open bytes unchanged); `tests/test_twin_stairs.py` (server accepts closed, refuses
  other values, add default closed); `tests/test_twin_stair_editor_js.py` (shelf choice).

### Task 2: Head-clearance openings and stacking (Codex)
- Stair field `opening`: `full` | `headroom`; absent = full. Server stores `headroom` and
  drops `full` (like `ceiling: flat`). New stairs default `headroom`.
- `static/twin/twin_ceilings.js` `stairOpening(stair, inset = 0, context = null)`: with
  `context = { building, cutLevel }` and `opening: 'headroom'`, trim the rectangle's foot
  end to `u0 = clamp((cutLevel.elevation - FLOOR_SLAB_FT - 80/12 - start) / rise * run, 0, run)`
  (start = the stair's level elevation). Without context or with full: today's rectangle.
- `stairHoles(building, level)` passes context per level. The stairwell ceiling block
  (~4117) uses the per-cut-level opening for edges and the trimmed opening (at the upper
  level) for flat and sloped ceilings; the sloped soffit starts at the trimmed edge.
- Stacking rules in both `services/twin_model_ops.py` and `editor/local_ops.js`
  `stairProblem`: refuse a solid stair whose footprint overlaps any other stair's hole on
  its own level (`Use closed or open for a stair above another flight.`); refuse a stair
  whose first tread rectangle overlaps any hole on its own level (`The foot of this stair is
  over the opening below.`). Existing stairs that already break a rule may stay unless the
  edit touches them (same pattern as the wall check's `previous`).
- `headClearance(building, stair)` exported from `twin_stairs.js`: lowest clear height
  above the nosing line to any slab underside or stacked flight underside over the flight.
  Shelf shows `Head clearance 7 ft 2 in`, flagged under 6 ft 8 in.
- Shelf: `Opening above: Head clearance / Full length`.
- Tests first: `tests/test_twin_stairwell_ceilings_js.py` (headroom hole on a two-storey
  and a three-storey stack, full unchanged), `tests/test_twin_stairs_js.py` (stack of
  L1->L2 and L2->L3 closed flights builds; the L2 slab exists under the upper foot;
  `headClearance`), `tests/test_twin_stairs.py` and `tests/test_twin_stair_ceiling_field.py`
  (field rules, both refusals), `tests/test_twin_stair_editor_js.py`.

### Task 3: Piece 1 checks and landing (Claude, manager)
Demo shot `twin-stairs-stacked` (tools/demo_seed.py, tools/demo_capture.py); look check in
default overview, building focus and first person; cost numbers; capabilities entry;
version bump; final review; land piece.

## Piece 2: railings

### Task 4: Railing model and auto sides (Codex)
`railing` field, rules both sides, `railingStretches(building, stair)` (walled/open per
side from real walls and openings), geometry for every look pre-merged per material,
newels, wall handrail brackets and returns, legacy `rail` path byte-identical.

### Task 5: Guard, materials and shelf (Codex)
Guard around the opening's non-head edges, `stair_baluster`/`stair_newel` kinds, library
lines, shelf fields (Look, Left, Right, Guard).

### Task 6: Piece 2 checks and landing (Claude)

## Piece 3: landings, L and U

### Task 7: Path model, rules and geometry (Codex)
### Task 8: Openings, ceilings, railings and first-person along the path (Codex)
### Task 9: Draw tool and landing handles (Codex)
### Task 10: Piece 3 checks and landing (Claude)

Pieces 2 and 3 get exact task detail before their first job, from what piece 1 lands.
