# Room fireplaces, cabinets, islands, built-ins, outdoor fireplaces

Build 52a72a. Order (updated 2026-12-17 after the owner's reference photos): room fireplaces (landed v2.499.1159), kitchen runs (landed v2.499.1161), runs across joined walls, built-ins, islands and kitchen details, outdoor fireplace. Each piece lands on its own and is usable the day it lands.

Nothing a person can do today is removed. The legacy `building.fixtures` rect boxes (counter, vanity, fridge) keep drawing as they do.

## Shared rules

- **Hand path and Argyle parity.** Every piece gets a tool, a Properties card, handles, a Scene row (search, visibility, lock) and one undo step per edit. Argyle gets add/update/delete ops in the same shape. Python validates and JS mirrors it, with a contract test on each side.
- **Materials** come from the Library through material slots, the same as porch fireplaces. No new texture units: slots reuse existing kits.
- **Draw cost.** Geometry merges per material slot. Each piece reports draws, triangles and any new programs, measured on demo data at High. The bake reruns once only for houses that hold the new piece kind (a bake key stamp that is present only when the piece is).
- **Fit is never silent.** A piece that does not fit is drawn with its overrun in red, and the card says by how much. Nothing shrinks on its own.

## Piece 1: room fireplaces, plus the porch mantel corner fix

**What the owner can do once it lands:** put a fireplace on any wall of a room, with the same firebox, mantel, hearth, Library insert model, fire switch and materials as a porch fireplace. A porch fireplace at a corner no longer pokes its mantel through the corner post.

### Record

`building.fireplaces[]` (new list; no count cap, see the owner rule on cost):

```
{id: "fire:<n>", host: {wall, side: "left"|"right"}, at, placement: "breast"|"flush",
 width_ft 3-12 (6), depth_ft 1-4 (2; breast only), surround_ft 2.5-20 (4.5),
 firebox {width_in 18-72, height_in 18-48}, mantel?, hearth?, model?,
 fire {switch?, on}, materials {surround, upper, outside, mantel, hearth}}
```

Ranges, defaults and the canonical form (defaults dropped) match `porch_fireplaces.js`. `at` is the centre along the wall in feet from the wall's first joint, and `side` is the room face. The room is the one on that face, at the wall's level.

### Placements

- **Breast:** a box that stands out into the room by `depth_ft`, from the room floor to its ceiling. The ceiling is the room's flat ceiling where one is set, otherwise the level ceiling. Under a vaulted room it follows the roof underside, using the same cell-plane clipping as the porch inset. It works on any wall. The firebox is recessed into the breast.
- **Flush:** the surround face sits on the wall face and the firebox is recessed into the wall. Exterior walls only, because the box behind the wall becomes an outside **chase** clad in the Outside material (default: the house siding). The chase runs from the foundation to the wall top. The wall gets a cut at the firebox opening, through the same span machinery that openings use. On an interior wall the card offers Breast only and says why.
- **Chimney above the roof:** a card button, **Add chimney above**, places the existing chimney piece over the fireplace body, sized to it, for both placements on an exterior wall. The chimney stays its own piece with its own card. This only adds an easier way to place one.

### Rules

- **Overlap.** A fireplace refuses to overlap doors, windows or another fireplace on the same wall face, and must fit between the wall ends, less the thickness of the walls that join there. The message names what it hits, as porch fireplaces do today.
- **Mantel ends (both kinds; this fixes the corner bug).** The mantel overhangs each side by 2 in unless something stands within 2 in of that side. That can be a room wall meeting the host wall, or, on a porch, a corner post, a porch side or a polygon edge. On that side the mantel stops at the body. The hearth gets the same rule.
- **Default materials (rooms):** Surround uses the fireplace surround role, as on porches. Upper uses the room's wall finish. Mantel and hearth match porches.

### Geometry and code

- Pull the porch fireplace body out of `twin_generator.js` (the inline block around lines 5690 to 6380) into a shared `static/twin/fireplace_body.js`. It takes a frame (plan origin, axis, floor, top cells, placement) and returns slot parts. Porch fireplaces and room fireplaces both call it. Porch output must stay identical: the existing porch geometry tests (`test_twin_porch_fireplace_geometry_js.py`) and parity corpus are the guard, with no rebake for porch houses.
- Fire, flames, embers, smoke and the fire light reuse `effects/fireplace_fixtures.js` and `live/emitters.js`, keyed by the new id kind.
- **Cost:** the same as a porch fireplace. Up to 6 slot draws per fireplace (surround, upper, outside, firebox, mantel, hearth), plus the existing fire draws. No new programs. Triangles are measured and reported.
- **Bake stamp:** `+room-fireplaces-1` only when a settled room fireplace exists. Porch houses get `+mantel-ends-1` only where the corner rule actually trims a mantel.

### Hand path

- A **Fireplace** tool beside Door and Window: click a wall face in a room.
- The card reuses the porch fireplace card fields, with Placement Breast/Flush, **Add chimney above** and the fit message.
- Slide and width handles. A Scene row under its room.
- Argyle: `add_fireplace(building, wall, side?, at?, placement?, ...)`, `update_fireplace`, `delete_fireplace`.

### Tests

Contract (Python and JS mirror), ops, geometry (breast, flush chase and wall cut, vaulted ceiling, mantel ends at a room corner and a porch corner post), editor card, scene parity, edit parity corpus, bake key, and a demo shot of a living-room breast fireplace on invented data.

## Piece 2: kitchen runs on walls

**What the owner can do once it lands:** lay out a full kitchen along walls, with counters, uppers, appliances and corners, in a chosen style.

- **Record:** `building.runs[]`, `{id "run:<n>", kind "kitchen", host {wall, side}, at (run start), elements[], style{}, materials{}}`. Each element is `{type, width_in, upper?: {type, ...}, model?}`. The run is as wide as its elements add up to.
- **Base element types:** base (doors or a drawer stack), sink base, dishwasher, range, cooktop base, oven tower (wall oven plus microwave, or a double oven), fridge (bare or panelled), tall pantry, filler, corner (blind or lazy susan; set automatically).
- **Upper types:** cabinet, glass cabinet, open shelf, hood, none. Stacked uppers offer Doors: Solid / Glass lower / Glass top / Glass both. Glass lower glazes only the lower tier and keeps the top solid; the oven tower, pantry and wine column keep Solid / Glass top / Glass both (a fridge's over-fridge cabinet takes all four).
- **Counter and backsplash:** the counter is continuous across base elements and breaks at tall elements. The backsplash runs up to the uppers.
- **Windows and doors:** uppers stop at a window. Base elements continue under a sill that clears the counter height. A door blocks the run, and the fit check reports it.
- **Corners:** two runs that meet at a wall corner are detected. The counter is mitred and the corner element is set for you.
- **Style:** door style (slab, shaker, raised panel, glass), hardware (bar, knob, cup, none), toe kick, crown.
- **Material slots:** box, doors, counter, backsplash, hardware, appliance.
- **Appliances** are procedural stainless by default. A Library model fits the element slot, like the fireplace model fit.
- **Cost:** door rails, panels and pulls are real geometry, merged per slot across the house. That is about 6 draws for every run together, roughly 3k triangles for a 20-door kitchen. Below High, door rails and pulls drop to flat fronts. No new textures.

## Piece 3: runs across joined walls

**What the owner can do once it lands:** run a kitchen (and, from the next piece, a built-in) along one flat room wall even where the model splits that wall into several walls because rooms behind it divide it.

The owner asked for this on 2026-12-17. In the model, a straight room face is often several walls end to end: a partition meeting from the far side splits the wall there. Today a run stops at its own wall's ends. The end check also pulls a run in by half the thickness of a partition on the far side, though that partition never touches this face.

- **Face line.** `wallFaceLine(building, host)` / `wall_face_line(...)` in `wall_face.js` / `twin_wall_face.py` walks from the host wall both ways through walls that:
  - share an end point
  - are collinear within 0.1 degree
  - put this face in the same plane within 1/4 in (so a change of wall thickness stops it)
  - have no wall meeting at the shared point on this side

  A wall meeting from the far side doesn't stop the line, and doesn't pull the end in. The result is the ordered list of walls with their offsets along the line, and its clear start and end, where the existing joining-wall rule still applies at the true ends.
- **Record:** unchanged. `host.wall` is the anchor wall and `at` is still measured from its first joint along the line. `at` may now be below 0 or past the anchor's length, onto the neighbouring walls. Saved runs don't change. Wall split and merge keep carrying runs as they do now.
- **What uses the line:**
  - run fit: the wall end, door, sill, fireplace, run and corner checks
  - window cuts on uppers
  - the default `at` and free spans (and fill, in the built-ins piece)
  - the corner pairing, at the line's true ends
  - the slide handle, which can cross a joint
  - geometry, which draws the run straight along the line (no change in shape)

  Openings, fireplaces and other runs on every wall in the line are collected in line coordinates.
- **Edits:** moving or deleting a wall in the line other than the anchor leaves the run in place, and the fit check shows any overrun in red. Deleting the anchor removes the run, as today. A window or door patch on any wall of the line also rebuilds runs that cross it.
- **Room fireplaces stay on one wall.** A flush fireplace cuts its own wall, and a fireplace straddling a split is rare. This can change later if it is wanted.
- **Cost:** none. It is frame math only, with no change to draws or triangles. No bake stamp, because geometry changes only for runs that were already overrunning a split.
- **Tests:** contract cases (both mirrors) for:
  - a face split by far-side partitions (spans)
  - a near-side partition (stops)
  - a thickness change (stops)
  - a non-collinear joint (stops)
  - a far-side partition not pulling the end in
  - an opening on a neighbouring wall seen by fit and window cuts

  Plus ops (a slide across a joint), a geometry check that the drawing is unchanged for single-wall runs, the editor slide, and edit parity.

## Piece 4: built-ins

**What the owner can do once it lands:** build a whole fireplace wall (a breast to the ceiling with a stone band, a full mantel, and alcove cabinets with shelves above that fill each side), a bookcase wall with a panelled TV bay, a mudroom bench with cubbies and hooks, a laundry wall, a breakfast-nook bench under tall cabinets, a window seat, a desk, or a hook rail on its own. They go on any room wall, in the same styles as the kitchen.

### Record

A built-in is a run of kind `built_in` in the same `building.runs[]` list, with the same host, `at`, element list, style, fit check and card as a kitchen run. Each element is a column with a **lower** part and an **upper** part.

```
{id "run:<n>", kind "built_in", host {wall, side}, at, fill?,
 top "ceiling" | {height_in 48-144},
 elements [{type, width_in?, variant?, upper?, model?}],
 style {door, hardware, toe_kick, crown, face_frame (true)},
 materials {box, doors, top, back, seat, hardware, appliance}}
```

- **Lower types:** `cabinet` (doors or drawers, 30 in top, 15 in deep), `shelves` (open, 12 in deep), `tall` (one closed cabinet floor to top), `bookcase` (open shelves floor to top), `desk` (30 in top over knee space, with a drawer), `seat` (18 in slab seat over cubbies, drawers, doors or open), `media` (24 in console), `laundry` (a bay for a washer and dryer, side by side or stacked, with a counter over or open; procedural front-loaders or Library models), `hook_rail` (a board with hooks at 64 in, no lower), `filler`.
- **Upper types:** the kitchen's (cabinet, glass, open shelf, none), plus `stacked` (two tiers of doors to the top), `panel` (an open panelled bay for a TV), `cubbies`, `lockers` (open bays with a back panel, top shelf and hooks) and `hooks` (a back board and a hook rail). Stacked built-in uppers offer Solid / Glass lower / Glass top / Glass both; full-height lowers do not take stacked uppers.
- **Where an upper starts:** right on the lower's top for shelves, panel, cubbies, lockers and hooks. 18 in above a counter-height top (cabinet, desk, laundry) for cabinet, glass and stacked. A seat under `stacked` gets an open 18 in back above the seat first (the nook bench).
- **Top:** `ceiling` (default) runs to the room's flat ceiling, else the level ceiling. Under a vaulted ceiling it stops at the lowest ceiling point over the run and the card says so. A crown on a ceiling-height run is a scribe crown against the ceiling.
- **Joined walls:** built-ins use the face line from piece 3, so a bookcase wall, laundry wall or any built-in spans a flat room wall that the model splits into several walls, with the same stops.
- **Fill:** with `fill` on, the run's width is the free span on the face line that holds `at`, across joints: between the nearest wall end (less the joining wall), door, fireplace or other run. Elements without a `width_in` share what is left equally. It is worked out from the current walls and pieces, so an alcove run follows the fireplace when the fireplace moves or grows. Fixed widths that add up to more than the span are a fit issue, drawn red as always.
- **Face frame:** on by default. One frame runs round the whole built-in, with stiles between columns and a rail under the crown, so a laundry wall or bookcase wall reads as one piece of joinery.
- **Windows:** uppers stop at a window, as in kitchens. A seat or other low lower passes under a sill. A tall lower or bookcase that crosses a window is a `window` fit issue.
- **Corners:** built-ins don't own corners in this piece. Two that meet at a corner butt; the second must start at the first's depth, or it is a `corner` fit issue.
- **Materials:** box and doors default to the `cabinet` kind; `top` and `back` (shelf backs, the TV panel) to the box; `seat` to a wood kind, in its own slot so a nook slab can be oak under painted cabinets; hardware to `stainless`; appliance to a white appliance finish.

### Fireplace wall

- **Stone band:** a new `surround.border_in` (0-12, default 0) on room and porch fireplaces. Above 0, the surround material is a band of that width round the firebox, and the rest of the face takes the Upper material (the room's wall finish, or paint). At 0 nothing changes.
- **Full mantel:** `mantel.style` is `shelf` (today's, the default) or `full`: legs either side of the band, a frieze across the top, and the shelf, all in the mantel slot. It comes through the shared fireplace body, so porch fireplaces get it too. Porch output stays identical at the defaults.
- **Fireplace alcoves:** a preset that adds two `fill` built-ins, one each side of a fireplace, each a 2-door `cabinet` with a top and `shelves` above to the ceiling.

### Hand path

- A **Built-in** tool in the More structure menu. Click a wall face in a room, then pick a preset: Bookcase wall, Fireplace alcoves (offered when the wall has a fireplace), Mudroom bench, Laundry wall, Nook bench, Window seat, Desk, Hook rail. A preset only fills in the elements; everything stays editable in the card.
- The card is the kitchen card with the built-in types, plus Fill space, Top (ceiling or a height) and Face frame. The fireplace card gains Stone band and Mantel style.
- Handles, a Scene row "Built-in" under its room, delete, multi-delete, lock and visibility, as kitchens.
- Argyle: `add_run` with `kind: "built_in"` and an optional `preset`; `update_run` and `delete_run` as kitchens. `update_fireplace` takes the new fields.

### Geometry, cost and bake

- Built by the kitchen run geometry module, extended with the new types. Stacked doors, panels, cubbies, lockers and hooks are real geometry at High. Below High: flat fronts, no pulls, no hooks.
- Merged per material slot per level with the kitchens. Built-ins add at most 3 draws per level for all built-ins together (top, back, seat; the rest share kitchen slots), plus the appliance slot if a laundry exists. No new programs or textures. Triangles measured on the demo at High and Low, and shown in the card like the kitchen.
- Bake stamps: `+built-ins-1` only when a settled built-in exists; `+fireplace-full-1` only when a fireplace uses a band or a full mantel. Other houses don't rebake.

### Tests

Contract and ops for the new kind, presets and fill; geometry for every type, fill following a fireplace, a vaulted ceiling top, the window rules, face frame, stone band and full mantel (porch fingerprints unchanged at defaults); editor card and presets; scene parity; edit parity; demo shots of an invented fireplace wall with alcove built-ins and of a mudroom bench.

## Piece 5: islands and kitchen details

**What the owner can do once it lands:** add an island or a peninsula, and finish a kitchen to the level of the reference photos: stacked uppers to the ceiling, a wood chimney hood, a rangetop with a pull-forward section, a farmhouse sink, beverage and wine columns, an appliance bay, a counter hutch, floating shelves, a fridge alcove and a full-height backsplash.

- **Islands:** a floor-hosted run `{host {floor}, at, rotation, faces front|both, seating {side, overhang_in}, ends {left, right: "panel"|"waterfall"|"legs"}}` with the kitchen elements and styles. The fit check keeps a 36 in walkway (a warning, not a refusal).
- **Island back and ends (owner, 2026-12-17):** a two-sided island's back row has its own depth (9-24 in) and its own layout: even, equal-size door bays by default, or its own element list; seating can overhang a shallow back. Ends: panel, full panel (covers the overhangs), waterfall, legs at the counter corners, shallow end cabinets or open shelves opening to the side, or none.
- **Peninsula:** a counter extension off a run's end on timber legs, with an apron and an open underside.
- **Island or table (owner, 2026-12-17):** an island has a top-level Island | Table choice. A table is just length, width, height and materials: a top on four legs with an apron, placed anywhere on the floor, and it may butt a counter to read as a peninsula.
- **Uppers:** `stacked` (from piece 4) in kitchens; `chimney_hood` (a tapered wood hood, painted or in a Library material) over a range or rangetop; `hutch` (a cabinet with doors standing on the counter); `niche` (an open microwave or appliance niche in an upper); `microwave` (an over-the-range microwave on a range or cooktop column, hung at the uppers' bottom line with a short cabinet above it to the uppers' top; it takes a Library model).
- **Cooking:** `rangetop` (a cooktop with drawers under it); a **pull-forward** section, where a group of elements stands 2-3 in proud of the run, with `fluted` fillers at its ends.
- **Sinks and drinks:** a `farmhouse` sink variant (apron front); `beverage_fridge` (under-counter, glass door); `wine_column` (full height, single or double).
- **Storage:** `appliance_bay` (an open lower bay with bins); `floating_shelf` uppers; a fridge alcove (a bridge cabinet over the fridge).
- **Appliance side panels (owner, 2026-12-17):** every appliance except a range has a finished panel on each side, inside its width: full height on a fridge or wine column, to the counter on the others. Per element: both, left, right or none. Fridge side panels are flush with the cabinet above, and the fridge stands proud of them.
- **Backsplash height:** counter to uppers (today's), or `full` to the ceiling on open wall.
- Same cost rules: new parts join the existing slots, and a new slot only where the material really differs (the chimney hood). Measured and shown in the card.

## Piece 7: bathrooms

**What the owner can do once it lands:** fit out a bathroom along its walls the way kitchens work today: vanities with sinks and faucets, mirrors with real lights round them, towers and shelves, a toilet, an alcove or drop-in tub, a walk-in or alcove shower with glass and full-height tile, and a freestanding tub on the floor. Every fixture takes a Library model.

It comes before the outdoor fireplace (owner, 2026-12-17). It reuses the run machinery (record, face line, fit, card, slide and live drag, slot batches, materials), so it is mostly new element types, not new systems.

### Record

A bath run is `kind: "bath"` in `building.runs[]`, wall-hosted like kitchens, on the face line, with fill, live drag and fit as runs have.

```
{id, kind "bath", host {wall, side}, at, fill?,
 counter_in 30-38 (34), depth_in 16-24 (21),
 elements [{type, width_in?, variant?, upper?, model?, faucet_model?}],
 style {door, hardware, toe_kick, face_frame (false)},
 materials {box, doors, counter, tile, glass, fixture, hardware, mirror}}
```

**Element types** (width range in inches and default):

| type | width | variants | notes |
|---|---|---|---|
| `vanity` | 18-72 (36) | doors, drawers, open, floating | one undermount sink; `double` sink variant from 60 in |
| `vessel_vanity` | 18-72 (30) | doors, drawers, open, floating | a vessel basin on the counter |
| `drawers` | 12-36 (18) | | drawer bank under the counter |
| `tower` | 12-24 (18) | | linen tower on the counter or floor to top |
| `knee` | 24-48 (30) | | makeup knee space with a drawer |
| `toilet` | 30-36 (30) | floor, wall_hung | clear width; fit warns under 30 in or 21 in in front |
| `tub` | 54-72 (60) | alcove, drop_in | 30-32 in deep; alcove gets tile to 84 in on its three walls |
| `shower` | 32-72 (48) | alcove, walk_in | pan and curb, tile to the ceiling, glass (door or fixed panel), valve and head |
| `filler` | 1-6 (3) | | |

**Uppers:** `mirror` (framed or frameless, width and height in the card, default the element width less 4 in and 36 in), `medicine` (recessed or surface cabinet with a mirror door), `shelf`, `none`. The uppers range opens as task 24 does for kitchens.

**Lights:** a mirror's card offers **Add lights**: a sconce either side, a bar above, or pendants either side. This adds real light fixtures (the existing light fixture records, positioned at the mirror), so they are lit, switchable and linkable to a Home Assistant light like any fixture, and they still work with no Home Assistant link. Deleting the run asks whether to keep its lights.

**Freestanding tub:** a floor piece, `kind: "bath_floor"`, hosted on a room floor like an island (`at`, `rotation`), one element `freestanding_tub` (54-72, 66; oval or slipper) with a floor-mounted filler. It reuses the island frame, move, rotate and live drag.

**Models:** `model` on every fixture element (sink basin, toilet, tub, shower valve and head, freestanding tub), `faucet_model` on sinks and tub fillers, `upper.model` on mirrors.

### Fit

Same shape and red drawing as runs. Kinds: wall end, door, window (a mirror or tower over a window), run, corner, plus bath clearances as warnings (card only): toilet side clearance (15 in from its centre to a wall or fixture), 21 in in front of a toilet or vanity, and the shower door swing.

### Mirrors

Mirrors use the room's reflection: a box-projected probe captured for each room that has a mirror, refreshed with the bake (the same box projection the pool and wet surfaces use). Cheap (no extra scene render per frame) and right for a mirror seen at an angle; close-up it shows the room, not a live mirror image. A true planar mirror (a second scene render per mirror) is out of this build. Cost: one probe per mirrored room, measured in texture units against the 16-unit budget, with no new unit when the probe slot is already bound.

### Geometry and cost

Built by the run geometry module with new bath part builders, merged per slot per level with the kitchens. New slots only where the material really differs: `tile` (shower and tub walls), `glass` (shower glass, shared glass material), `fixture` (white vitreous china for sinks, toilet and tubs, no new texture), `mirror`. Each adds a draw only when used. Below High: flat fronts, no hardware, simpler fixture shapes. Bake stamp `+bath-1` only when a bath run exists. Triangles measured on the demo at High and Low and shown in the card.

### Hand path

A **Bathroom** tool in the More structure menu: click a wall face, then a preset (Single vanity, Double vanity, Vanity and tower, Toilet, Alcove tub, Walk-in shower, Tub and shower combo); and a **Freestanding tub** tool that clicks a floor. The card is the run card with the bath types. Scene rows "Bathroom" and "Tub". Argyle: `add_run` with `kind: "bath"` and `preset`.

### Pieces

- **7a, Vanities and mirrors:** the bath run with vanity, vessel vanity, drawers, tower, knee, filler; mirror, medicine, shelf; lights; faucets; models. Usable alone: a full vanity wall.
- **7b, Toilets, tubs and showers:** toilet, tub, shower, freestanding tub, tile and glass slots, clearances.

### Tests

Contract and ops (mirrors, refusals, fit, clearances, presets, lights add and keep), geometry (each type, fingerprints of kitchens and built-ins unchanged, slots only when used, Low), editor (tool, presets, card, lights), scene and edit parity, demo shots of an invented bathroom.

## Piece 6: standalone outdoor fireplace

Comes after piece 7.

**What the owner can do once it lands:** place a freestanding masonry fireplace in the yard.

- A yard piece: `{at, rotation, width_ft, depth_ft, height_ft, chimney {height_ft}, hearth?, mantel?, fire, materials}`.
- Built by the shared `fireplace_body.js` with a closed back and its own chimney stack and cap, standing on the ground height at its footprint. It gets the stone band and the full mantel from piece 4.

## Outside this build

Shiplap and wainscot wall finishes, and a bi-fold pass-through window. Both are filed as ideas.

