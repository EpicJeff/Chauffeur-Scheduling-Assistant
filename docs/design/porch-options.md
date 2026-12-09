# Porch options: screened sides, railings, doors and fireplaces

Hub item `add-more-porch-options-screened-porch`, build 4dbccf. Owner references: a
screened porch with framed screens over a picket rail and a fireplace on the far side,
and a raised screened porch whose fireplace bumps out past the porch edge.

## What the owner can do when this lands

- **Piece 1, Sides.** Set a porch's sides to Open, Railing or Screened. Screened builds
  framed screen panels between the posts, with a mid rail and pickets, a knee wall or
  more screen below it. Railing puts a guard rail on an open porch. Every part has its
  own material slot. Any single side can be left open from its side card.
- **Piece 2, Porch doors.** Add a door to an open side, slide it along the side, set
  width, height and hinge, or give it a model. It cuts its own gap in the screen or
  railing. On a side with stairs it lines up with the stairs.
- **Piece 3, Fireplace.** Add a fireplace to an open side: a full-height wall with a
  firebox, inset inside the porch or bumped out past the edge. Separate surround and
  upper-wall materials, an optional beam mantel and hearth, a firebox model that
  replaces the built-in one, and a fire that follows a linked switch or an on/off toggle.

## Today

- `porches_detail[].screened` (bool) exists. Only the floor-plan reader sets it; no
  editor control or Argyle op edits it. The generator (`twin_generator.js`
  `screenSpans`) draws one flat translucent `screen` sheet per post span, floor to
  roof, skipping spans covered by house walls.
- Porch stairs (`porch_stairs.js`, `services/twin_porch_stairs.py`,
  `editor/porch_stair_shelf.js`) are the pattern for things on a porch side: `at` on
  the outline, attached to the nearest open side, open spans from `open_spans`, side
  selection on the card, slide and width handles, Scene rows, patch-scoped edits.
- Railings: `buildRailing` (`fence_geometry.js`), styles pickets, cable, panel.
- Skirt panels: `panelPrism` half-inch prisms (`twin_porch_foundation.js`).
- Fire: the `fire` effect (`effects/fire.js`) takes a point or a path, emits light as
  the fire pit does. Model anchors (`model_anchors.js`,
  `services/twin_model_anchors.py`) already reserve an `effect` kind.

## Piece 1: Sides

**Model.** `porches_detail[].sides`:

```
{ type: 'open' | 'railing' | 'screened',
  rail_in: 36,                      // mid rail (screened) or rail top (railing), 24-42
  lower: 'pickets' | 'cable' | 'panel' | 'knee_wall' | 'screen',   // screened; railing takes the first three
  skip: [[x, y], ...],              // points on sides left open, like stair `at`
  materials: { frame, screen, lower, knee } }   // slot records, null = default
```

- Absent `sides` = open. A legacy `screened: true` reads as
  `{type: 'screened', lower: 'screen'}` (closest to today's floor-to-roof sheet).
  Writing `sides` removes `screened`. The floor-plan reader keeps writing `screened`.
- A skip point attaches to the nearest open side within 1 ft, as stairs do; a lost
  skip is dropped on the next write.
- Python validation in `services/twin_porch_sides.py`, JS mirror in
  `static/twin/porch_sides.js` (pure plan geometry, no THREE), same pattern as stairs.

**What gets built**, on every open span of every open side (`open_spans`), between
posts (the posts are the verticals), minus stair widths (piece 2 adds door widths):

| Part | Screened | Railing |
|---|---|---|
| Bottom plate | 3.5 x 1.5 in on the floor | none (pickets stand on the floor) |
| Mid rail | 3.5 in face at `rail_in`, 1.5 in deep | top cap at `rail_in` |
| Lower | pickets / cable / panel via `buildRailing`, a 3.5 in knee wall (`panelPrism`), or screen | pickets / cable / panel |
| Screen | thin pane from mid rail to top rail | none |
| Top rail | 3.5 in face under the porch beam (or the roof/ceiling where no beam) | none |
| Mullions | a vertical frame member where a span is over 6 ft, splitting it evenly | none |

- The top rail meets the porch beam's underside on the post line. Build 0a6258
  (piece 2, porch framing) is moving the beam onto the post line; this piece reads
  the beam bottom from the same generator value, so it follows their change. We merge
  `main` after it lands and recheck.
- Stairs on a screened side leave a gap at the stair width with frame members on
  both sides; piece 2's door fills it.
- Sloped ground does not matter: everything stands on the porch floor.

**Materials.** Frame defaults to the porch's post (column) material, so it batches
with the posts. Screen defaults to the built-in `screen` look (transparent, no
shadow, no bake). Lower defaults to the stair railing default (plain black metal).
Knee defaults to the building's siding. Each slot uses the existing slot rows.

**Editor.**
- Porch card: a **Sides** section with Open / Railing / Screened, Rail height, Lower
  (screened only) and the slot rows for the parts that exist.
- Side card (a selected porch side, as for stairs): **Screen this side** /
  **Rail this side** toggle, which writes or removes a skip point. House sides show
  nothing.
- Clicking a screen, frame or rail selects the porch (part `porch_sides`).

**Ops / Argyle.** `update_porch_sides {building, porch, ...fields}` through the
existing ops path, undo and Argyle ops list; the house tool text gains one line.
Refused on ghost and proposal porches.

**Cost budget.** Per screened porch: frame +0 draws (joins the post batch), screen +1
(transparent), pickets +1, knee wall +1 only when chosen. Railing: +1. No new
shader programs, no samplers (16-unit budget untouched), no new passes.
Triangles: about 12 per picket at 4 in spacing (a 40 ft run is about 1.4k).
Frame and knee wall bake into the atlas; screens do not (shadowless built-in).
`BAKE_GENERATOR_VERSION` advances only in the atlas key of porches with `sides` or
`screened`: those houses rebake once.

**Patching.** Sides edits scope to the porch assembly (`structure_patch.js` adds
`sides` beside `columns`, `stairs`, `screened`), with edit-parity cases.

## Piece 2: Porch doors

**Model.** `porches_detail[].doors`, a list of:

```
{ id: 'pdoor:<porch>:<n>', at: [x, y], width_ft: 3, height_in: 80,
  hinge: 'left' | 'right', swing: 'out' | 'in',
  model?: <library model id>, materials?: { frame, screen } }
```

Width 2-6 ft (a pair over 4 ft draws as double doors), height 72-96 in and under the
top rail. Same attach, overlap and refusal rules as stairs (open side, no overlap
with another door or a fireplace). A door may overlap stairs: that is the point.

**Geometry.** On a screened side: the door's frame (jambs and head in the side's frame
material) and a screen door leaf (stiles, rails, a mid bar at the side's `rail_in`,
screen panes), closed. On a railing side: a gate leaf in the railing style. On an
open side: frame and leaf only. A model replaces the leaf, fitted to the door hole
the way an opening's model fits its wall hole.

**Lining up with stairs.** Adding a door on a side with stairs centres it on the first
stairs; adding stairs on a side with a door centres them on the door. Moving one
does not drag the other.

**Editor.** Side card gets **Add door** beside Add stairs; a selected door has Width,
Height, Hinge, Swing, Model and two slot rows, a slide handle and two width handles,
Delete, and a Scene row under its porch (kind `porch_door`).

**Ops / Argyle.** `add_porch_door`, `update_porch_door`, `delete_porch_door` in
`services/twin_porch_doors.py`.

**Cost.** Default door joins the frame and screen batches: +0 draws. A model door is
one model instance (its own draws, as opening models). Out of scope: animated open
state and an HA contact sensor link (asked later if wanted).

## Piece 3: Fireplace

**Model.** `porches_detail[].fireplaces`, a list (normally one):

```
{ id: 'pfire:<porch>:<n>', at: [x, y], placement: 'inset' | 'bump_out',
  width_ft: 6, depth_ft: 2, surround_ft: 4.5,
  firebox: { width_in: 36, height_in: 30 },
  mantel?: { height_in: 54, depth_in: 8, thick_in: 8 },
  hearth?: { depth_in: 18, raise_in: 0 },
  model?: <library model id>,
  fire: { switch?: <entity id>, on: false },
  materials?: { surround, upper, mantel, hearth } }
```

Width 3-12 ft, depth 1-4 ft, surround height 2.5 ft up to the full wall height.
Attach, overlap and refusal rules as stairs and doors.

**Geometry.**
- A box from the porch floor to the porch beam underside / ceiling / roof underside
  (the same `topAt` the posts use). **Inset**: its back face is on the porch side and
  it extends `depth_ft` into the porch. **Bump-out**: its inner face is on the porch
  side and it extends `depth_ft` out.
- **Bump-out support (owner, 2026-12-08).** A bump-out is cantilevered off the floor
  joists: the porch footprint, posts and foundation do not change. Its bottom is the
  bottom of the porch floor framing (the floor band), closed underneath with a soffit
  in the upper material. Nothing runs to grade.
- **Bump-out shed roof (owner, 2026-12-08).** Where the bump-out stands past the porch
  roof's eave, it gets its own small shed roof sloping outward: high edge tucked just
  under the porch eave soffit/fascia, the porch roof's pitch (4:12 if the porch roof
  is flat), the porch roof's roofing and fascia materials, a 6 in overhang on the
  front and both rakes. The roof is a rain receiver and sheds streams off its low
  edge like any eave (no gutter). Where the porch roof covers the whole bump-out,
  the body meets the roof underside as an inset does. No flat cap anywhere.
  Chimneys through the roof are out of scope.
- The lower `surround_ft` is the surround material; above it, the upper material.
- The firebox is a recess `firebox` wide and high, centred, 16 in deep, built from
  the surround with a dark firebox back (a plain near-black material in the
  generator's `plain()` style, like `screen`; no texture, no new program).
- Mantel: a beam box at `height_in`, the full surround width plus 2 in each side.
- Hearth: a slab in front of the firebox, `depth_in` deep, firebox width plus 8 in.
- Posts inside the fireplace width are left as they are (hidden inside it). Sides
  and railings skip its span.

**Firebox model.** A chosen model replaces the built-in firebox, fitted to the firebox
opening the way opening models fit their holes. Its `mount` anchor (or back centre)
sits on the opening's back centre.

**Fire.**
- Model anchors gain kind `effect` with `effect: 'fire'`: a point, or a point plus
  `to` for a row of flames along the logs. The model's anchor editor gets **Add fire
  point**, next to light points. Validation in `twin_model_anchors.py`.
- The built-in firebox carries its own fire anchor (a 24 in row on the log line).
- A model with no fire anchor shows no fire; the card says "This model has no fire
  point" with a button that opens its anchors.
- **State (owner ruling 2026-12-08):** the twin shows the house as HA says. With a
  switch linked, the switch decides (stale or unavailable = off). With no switch, the
  fireplace's own **Fire on** toggle decides, default off. Domains as effect fixtures:
  switch, light, input_boolean, fan.
- A lit fire uses the existing fire effect and emits its warm light as fire effects do.

**Editor.** Side card gets **Add fireplace**; a selected fireplace has Placement,
Width, Depth, Surround height, Firebox size, Mantel (toggle and fields), Hearth,
Model, Fire switch picker and Fire on toggle, four slot rows, slide and width
handles, Delete, a Scene row (kind `porch_fireplace`).

**Ops / Argyle.** `add_porch_fireplace`, `update_porch_fireplace`,
`delete_porch_fireplace` in `services/twin_porch_fireplaces.py`.

**Cost.** Default fireplace: +2 draws (surround and upper; mantel and hearth join
them when they share a material; firebox back joins the surround batch), about 150
triangles. Lit fire: +2 draws and the fire light, only while lit. No new programs,
no samplers. Rebake once for houses with a fireplace.

## Tests (per piece, written first)

- Python: validation and ops (`test_twin_porch_sides_ops.py`,
  `test_twin_porch_doors_ops.py`, `test_twin_porch_fireplaces_ops.py`), legacy
  `screened` read, refusals, undo.
- JS (node): geometry contracts (spans, panel splits, gaps at stairs/doors/fireplaces,
  top rail under the beam, inset/bump-out extents, fire anchor in world space), JS =
  Python parity on attach and spans, edit-parity cases for each edit, editor card
  tests.
- Live Chrome: each piece's controls on the demo house; screenshots of the default
  overview, the porch focus and a close-up, before and after.
- Demo shots: `twin-porch-screened`, `twin-porch-door`, `twin-porch-fireplace` in
  `tools/demo_capture.py` with demo data in `tools/demo_seed.py`.

## Pieces

1. **Sides** (screened and railing). Usable alone: the owner can screen or rail any
   porch.
2. **Porch doors.** Usable alone: doors in screened sides and gates in railings.
3. **Fireplace**, with fire anchors on models. Usable alone.
