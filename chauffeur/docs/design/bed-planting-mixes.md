# Plant beds place their own plants

Summary for approval: `bed-planting-mixes-summary.md` (same folder).

## Goal

A bed fills itself with plants from a reusable **planting mix**. The mix lives in the Library, one mix serves many beds, and editing the mix updates every bed that uses it. Single plants in a bed can still be removed or moved by hand, and a bed can be turned into ordinary plants at any time.

Owner decisions (2026-12-16):
- Plants are generated live from the bed shape, the mix and the bed's seed. They are not stored as plant records.
- Single-plant control is option 1: Remove and Move on a generated plant, remembered by the bed through Shuffle and mix edits, plus **Make editable plants** for full control.

## What exists today

- `site.beds[]`: polygon, height, elevation, `fill` material slot (`services/twin_plan.py`, `services/twin_site_shapes.py`).
- `site.planting[]`: `at`, `height`, `scale`, `scale_axes`, `rotation`, `seed`, and one of `preset` (kit EZ-Tree preset), `species` (Library > Plants, `services/twin_plants.py`) or `asset: import-*` (imported plant model).
- Rendering (`static/twin/twin_yard.js`, part `plants`): on High each planting generates its own EZ-Tree (10-55 ms CPU each). On Low each look shares one baked card. Imported plant models use the furniture path: loaded once and cloned. The viewer merges static meshes (`mergeStatic`), so draws do not grow per plant, but CPU build time and triangles do.
- The yard builder (`services/twin_compose.py`) lays foundation beds with shrubs in groups as ordinary plantings. It is unchanged by this design.

## Data

### Planting mix record (new)

One JSON file per mix under the twin data folder, `services/twin_plant_mixes.py`, the same pattern as `twin_plants.py` (lock, revision, archive, duplicate, page-stream publish). Routes are parent-gated with a wall-or-service read, each with an auth rule:

- `GET/POST /api/house/editor/plant-mixes`
- `PATCH /api/house/editor/plant-mixes/{id}`
- `POST /api/house/editor/plant-mixes/{id}/duplicate`

```
{
  "id": "mix-<12 hex>", "name": "Shade border", "archived": false, "revision": 3,
  "fill": 0.8,            // 0.1-1: how full the bed gets (share of candidate spots kept)
  "inset_ft": 0.5,        // 0-3: keep plant centres this far inside the outline
  "rows": [
    {
      "id": "r-<8 hex>",                     // stable; seeds this row's random stream
      "plant": {"preset": "bush_1"} | {"species": "plant-…"} | {"asset": "import-…"},
      "height_ft": [1.5, 2.5],              // min, max (Y)
      "width_ft":  [1.5, 2.5],              // min, max (X)
      "depth_ft":  [1.5, 2.5],              // min, max (Z)
      "keep_proportions": true,             // true: one size pick drives all three axes
      "weight": 1,                          // 0-10: how often this row is picked relative to the others
      "clump": [1, 3],                      // group size min, max
      "clump_spread": 0.5,                  // 0-1: tight (touching) to loose
      "place": "edge" | "centre" | "anywhere",
      "edge_band_ft": 2,                    // 0.5-10: band width for edge / centre
      "spacing": 1.0,                       // 0.5-2: multiplier on the plant's footprint radius
      "random_facing": true
    }
  ]
}
```

The revision bumps only on a visual change (rows, fill, inset). Name and archive do not bump it. The server validates every field and clamps ranges. A static range table `static/twin/plant_mix_fields.json` drives both the server validator and the Library controls, like `plant_options.json`. An archived mix keeps drawing in beds that use it. It only drops off the pick lists.

### Bed fields (new, all optional)

```
"plants": {
  "mix": "mix-…",
  "seed": 1,
  "holes": [[x, y, r], …],       // removed spots: no generated plant centre within r ft (piece 3)
  "pins":  [{"row": "r-…", "at": [x, y], "size": [w, d, h], "rotation": deg, "seed": n}, …]   // moved plants (piece 3)
}
```

`holes` and `pins` are in plan (world) feet, like the bed polygon. Every operation that moves the bed polygon moves them with it: drag, rotate, group transform, mirror, Move to, copy and paste. Reshaping the outline leaves them in place, and the bed drops any that end up outside it with a note on the card. A pin whose row no longer exists in the mix is dropped with the same note.

## Scatter (pure, deterministic)

`static/twin/bed_scatter.js`, pure (no three.js), Node-tested:

`scatterBed(bed, mix, {footprint(row) -> {w,d,h at unit size}, obstacles}) -> [{key, row, at, size:[w,d,h], rotation, seed}]`

1. Generation depends only on the bed outline, `inset_ft`, mix, `seed`, `fill` and static polygon blockers. Pins are not part of sampling; they are appended after generation, exactly as stored, and are unaffected by `fill`.
2. Candidates come from Poisson-disk sampling inside the outline, shrunk by `inset_ft`. The radius for each candidate comes from its chosen row's sampled size × `spacing`, so large and small plants pack correctly.
3. Choosing a row:
   - Each new clump picks a row by `weight` among the rows allowed at that spot.
   - `edge`: within `edge_band_ft` of the outline. `centre`: farther than that. `anywhere`: no limit.
   - The clump then places `clump` [min, max] plants of the same row around its seed point. The ring distance is set by `clump_spread`.
4. Static blockers and post-filters:
   - During sampling, a candidate is rejected when it overlaps another generated plant (spacing-scaled footprint) or sits on a static polygon blocker (building footprint, porch, hardscape or pool).
   - After sampling and before `fill` thinning, a post-filter drops generated plants touched by hand edits or site circles without moving any other plant:
     - a generated plant whose centre falls inside a hole (`distance < r`) is dropped
     - a generated plant that overlaps a pin using physical radii (`max(w, d) / 2`) is dropped
     - a generated plant whose centre lies within a hand-placed planting's, ground fixture's or device's circle radius is dropped
5. `fill` keeps that share of the surviving generated spots. The sampler always runs to full and then thins, so `fill` never reshuffles the layout.
6. The random stream is `hash(bed.id, seed, row.id)`. Changing one row's settings does not move the clumps of other rows that do not collide with it.
7. Each generated plant gets a stable `key` (`row.id` + index in that row's stream), which pick and Make editable use. Because holes, pins, hand plantings, fixtures and devices are post-filtered rather than placed during sampling, keys, positions and sizes of untouched plants stay stable under hand edits.

The bed outline is the bed polygon. A bed on a slope or raised (`height`, `elevation`) plants on its top surface. `groundAt` plus the bed height gives the base, as the fill surface already does.

## Rendering and cost

`static/twin/bed_plants.js` builds the plants for every bed with a mix. `twin_yard.js` calls it inside the `plants` part (procedural rows) and the `furniture` part (imported rows), so bake, seasons and the mower see them through the same objects.

- **High, procedural rows: variants plus copies.**
  - Each row generates up to 3 seed variants per mix revision (cached by look + variant, shared by every bed using that mix).
  - Each plant is a transformed copy of one variant, with its own season hue written into the `seasonLeaf` attribute.
  - In the viewer, each bed's plants merge into one group per material (`mergeStatic`), so draws stay flat and frustum culling works per bed.
  - The editor keeps per-plant objects so a plant can be picked.
  - Build time grows with rows, not plants.
- **High, distance level of detail.** Beyond 120 ft from the camera (the setting lives in `twin_tiers.js`), a bed's plants swap to the Low cards for their looks (the same card bake as Low). Up close, triangles grow only with the beds actually near the camera.
- **Low.** One card per look, as today.
- **Imported rows.** Loaded once per asset, cloned per plant, merged per bed in the viewer, as furniture is today.
- **Bake.** Generated plants occlude like hand-placed plants:
  - The bake geometry key (`bake/geometry_key.js`) already includes `beds`. It also gains `plant_mixes: {id: revision}` for mixes in use.
  - `services/twin_lighting_rev.py` mirrors this the way it mirrors species revisions.
  - Changing a mix makes baked lighting stale only in houses whose beds use it.
- **Seasons.** `sky/season_touches.js` reads a plant's data from its object's userData instead of `site.planting[yardPlantIndex]`, so generated plants drop leaves too.
- **Mower.** `live/mow_zones.js` already keeps the mower out of beds, so no change is needed.
- **No new shaders, programs or texture units.** Variants reuse EZ-Tree's bark and leaf maps and the existing card material.

**Cost readout.** The Library mix editor shows triangles, plants and build time per 100 sq ft on High, measured on its sample bed. The bed card shows its plant count and triangles. An amber note appears above 150k triangles per bed on High. It is a warning, never a block. There is no hidden cap.

### No plant limits; show the cost instead (owner rule, change 1)

Performance is a balance of everything in the twin, so no single kind of thing gets a hard count limit. Plants show what they cost, the way the lawn does, and get as cheap as we can make them.

- **No caps on plants or beds.** `planting` and `beds` leave `twin_plan.CAPS`. `normalize()` no longer truncates them, and nothing refuses on count: not Make editable plants, not the yard builder (`twin_director.py`), not the dock. The other lists (walls, rooms, furniture, terraces, roof sections, fireplaces) follow in a separate build, filed as an idea.
- **Plant cost readout, like the lawn.** `view.plantStats()` returns plants placed (hand and bed), drawn now, near (full geometry) and far (cards), triangles and draws, kept as running counts by the yard build and the distance swap, never by walking the scene per frame.
  - The yard's plant look card shows `Plants 420 placed · 180 drawn now · 1.2M triangles · 38 draws`, live like the lawn's blades line.
  - The bed card shows the bed's own count and triangles (piece 1 as built), and **Make editable plants** shows the cost before and after in its confirm: as a bed, then as editable plants.
  - **The slow-frame guard becomes generic.** Today `editor/slow_frame_guard.js` knows only the lawn, and its one fix is lowering the lawn density. It becomes a list of cost sources. Each source reports from live data: its label, its share of the scene (triangles and draws), a detail line, and zero or more fixes worked out from that data (each a label and an op, or a Select). The guard ranks the sources by share and shows each one's fixes.
    - **Lawn:** the current behaviour moves into a source unchanged (the density estimate and Open lawn card).
    - **Plants:** fixes include *Lower fill on <bed> to N%*, worked out for the frame target the way the lawn density is, for the heaviest bed. Also *Select* for the three heaviest beds or hand-plant groups.
    - A bed may override the shared mix fill with `plants.fill` (0.1-1) through `set_bed_plants`. The bed card exposes Fill (%) and the guard uses the same operation; lowering one bed never changes other beds using its mix. Pinned plants stay in place.
    - **Scene:** stays as the catch-all row.
    - Other heavy things (lights with shadows, water, imported models) plug in later as sources without touching the guard. That work goes into the idea filed for the other lists.
- **Make hand plants cheap (piece 2, below).** Hand plants go through the same shared path as bed plants:
  - One generation per (look, seed), shared by every plant with that look and seed, hand or bed. Plants converted from a bed already use the bed's 3 variant seeds, so converting a bed costs the same as leaving it a bed.
  - In the viewer, copies of one generation draw as one `InstancedMesh` per material, with the season hue per instance. The editor keeps pickable per-plant objects, as beds do.
  - The 120 ft card swap applies to hand plants too.
  - New hand plants pick one of their look's 3 shared variants by default. A plant given its own seed still works, at the cost of its own generation. Existing plants keep their seeds and their look.
  - Budget to prove: 300 hand plants over 6 looks on the demo house at High, with build time, generations, draws and triangles reported close up and in the default overview, before and after.

**Budget to prove before landing piece 1**, on the demo house at High and Low:
- A 150 sq ft bed with a 4-row mix: at most 300 ms build on High and 0 extra draws in the viewer.
- Triangles reported for the close-up and the default overview, with the default overview showing the distance swap.

## Editor

- **Library > Mixes** (new tab beside Plants and Models), in `static/twin/library_page/plant_mixes.js`:
  - Tiles with thumbnails rendered from the sample bed. New, Rename, Duplicate, Archive, Show archived. `?mix=<id>` opens one.
  - The editor screen shows a row list. Each row has a plant picker (kit presets, species and imported plant models, with thumbnails) and its controls from the range table.
  - Live preview: a 12 × 4 ft sample bed plus a kidney-shaped bed, with a 6 ft figure. Seed and Shuffle work on the preview.
  - Unsaved edits flush on tab switch and page hide. A failed save keeps the edit for retry, like Plants.
- **Editor Library dock:** mixes appear in their own group. Dragging a mix onto a bed assigns it. Dropping it anywhere else does nothing and says "Drop a mix onto a bed."
- **Bed card, Plants section:**
  - Mix picker (None by default) and an **Edit mix** link to the Library.
  - Seed and **Shuffle**.
  - Plant count and triangles.
  - **Make editable plants**: one undo step. It writes every generated plant as an ordinary `site.planting` entry and clears the bed's mix.
  - (Piece 3) **Restore removed plants**, which clears the holes.
- **Saving a mix** refreshes open editors and views over the shared page stream. Only beds using that mix rebuild.

### Single plants (piece 3)

- Clicking a generated plant selects it as a bed plant. The outline highlights the plant and its bed.
- The card says "<plant name> in <bed name>, from <mix name>" and offers:
  - **Remove**: adds a hole the size of the plant's footprint.
  - **Move**: gizmo drag. The plant becomes a pin and lands where it is dropped, inside the bed.
  - **Make editable**: this plant only. It becomes an ordinary planting, and a hole goes where it stood.
  - **Select bed**.
- Delete and arrow keys act on the selected bed plant the same way.
- Undo covers each action.

## Argyle

Argyle gets the same operations as the card, through the same save path:
- set a bed's mix and seed, shuffle, and make editable plants
- remove or move a generated plant (piece 3)
- list mixes

Creating and editing mixes stays in the Library. Argyle does not edit mixes.

## Pieces

1. **Beds fill themselves.** Mix records and routes, Library > Mixes, scatter, High variants plus distance swap, Low cards, bake key, seasons, bed card (mix, Shuffle, Make editable plants), drag a mix onto a bed, Argyle set mix and shuffle, demo shots.
   - What you can do: build a mix once, drop it on any number of beds, Shuffle each bed, and change the mix to update them all. Convert a bed to ordinary plants when you want full control.
   - Lands with today's 300-plant limit: converting a bed that would pass it refuses with the reason.
2. **No plant limits, with a cost readout (change 1).** Plant and bed caps removed; the plant look card shows the live plants line; Make editable shows the cost before and after; the slow-frame guard becomes a list of cost sources with a Plants source.
   - What you can do: place as many plants as you like and see what they cost, with one-tap fixes when frames slow.
3. **Cheap hand plants.** Shared generations per (look, seed), instanced drawing in the viewer, 120 ft card swap for hand plants, new hand plants on shared variants.
   - What you can do: fill the yard with hand-placed plants, or convert big beds, without the twin slowing down plant by plant.
4. **Hand edits inside a bed.** Pick a generated plant: Remove, Move, Make editable, Restore removed plants. Holes and pins follow bed moves. Argyle remove and move.
   - What you can do: fix single plants in a mix-filled bed without giving up live updates.

## Out of scope (ideas)

- The yard builder and art director filling beds with mixes instead of single shrubs.
- Height sorting (tall plants at the back, against the wall).
- Ground cover and spreading plants as a continuous mat.

## Tests

- `test_twin_plant_mixes.py`: service and routes, validation, revision rules, auth rules.
- `test_twin_bed_scatter_js.py`:
  - same input gives the same output, and a fill change keeps the same layout
  - edge, centre and anywhere placement; clump sizes; spacing
  - obstacles, holes and pins
  - a change to one row leaves other rows' clumps in place
  - key stability
- `test_twin_bed_plants_js.py`: variant cache, merge, distance swap and imported rows. Adapted from `test_twin_plant_species_js.py`.
- `test_twin_library_mixes_js.py`, `test_house_library_page.py`: the Library tab.
- Bed card and editor tests: mix assignment, Shuffle, Make editable plants, and (piece 3) Remove and Move with holes and pins following group transforms.
- Bake key and lighting rev parity (JS and Python).
- Demo shots `library-mixes` and `twin-bed-mix` (invented demo house, High and Low, close-up and default overview).
