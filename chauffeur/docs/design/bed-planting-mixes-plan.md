# Plant beds place their own plants: plan

Design: `bed-planting-mixes.md`. Implementation goes to Codex. Reviews go to Gemini, or to Claude when Gemini is out.

## Piece 1: Beds fill themselves

### Task 1. Mix records, routes, bed field (Codex)

- `static/twin/plant_mix_fields.json`: the range table for mix and row fields (design "Data"). Each entry has path, label, min, max, step, int and enum.
- `services/twin_plant_mixes.py`: mirrors `services/twin_plants.py`.
  - Folder `<DATA_DIR>/plant_mixes/`, `revision.json`, ids `mix-<12 hex>`, row ids `r-<8 hex>` (created by the server when missing).
  - Functions: `create`, `update`, `duplicate`, `archive`, `get`, `catalogue(include_archived)`.
  - The revision bumps only on `rows`, `fill` or `inset_ft`.
  - Row validation:
    - `plant` must be exactly one of preset (in the kit preset list used by `twin_plants`), species (an existing record) or asset (`import-*`, kind plant).
    - Ranges are clamped from the table, and every min must be at or below its max.
    - A mix has at most 12 rows.
- `main.py`:
  - `GET/POST /api/house/editor/plant-mixes`, `PATCH /api/house/editor/plant-mixes/{mix_id}`, `POST /api/house/editor/plant-mixes/{mix_id}/duplicate` (parents).
  - `GET /api/house/twin/plant-mixes` (wall or service): `{revision, mixes: {id: record}}`.
  - Add rules in `services/auth.py` beside the plants rules, including the line 768 list.
- `services/twin_plan.py`: optional bed `plants`, cleaned on read.
  - `mix` is an id string.
  - `seed` is an int from 0 to 2^31-1, default 1.
  - `holes` is a list of `[x, y, r]` with r from 0.1 to 20, at most 500.
  - `pins` is a list of `{row, at, size: [w, d, h], rotation, seed}`, at most 500.
  - An invalid `plants` is dropped with a note, and the bed itself stays.
- `services/twin_lighting_rev.py`: `plant_mixes: {id: revision}` for mixes referenced by beds, mirroring the species block. Houses without mixes keep their fingerprint.
- Tests: new `tests/test_twin_plant_mixes.py` (service, routes through TestClient, auth, revision rules, bed field cleaning, lighting rev). Update `tests/test_twin_plants.py` only if a shared helper moves.

### Task 2. Scatter (Codex)

`static/twin/bed_scatter.js`, pure ES module, no three.js.

```
scatterBed(bed, mix, { blockers = [], circles = [] } = {})
  // bed: {id, polygon:[[x,y]...], plants:{seed, holes, pins}}
  // blockers: polygons no plant centre may sit in, and no footprint may overlap
  //   (buildings, porches, hardscape, pool)
  // circles: [{at:[x,y], r}] hand plants, ground fixtures, devices
  // returns [{key, row, at:[x,y], size:[w,d,h], rotation, seed, pinned?:true}]
```

Rules (design "Scatter"):
- Pins first.
- Poisson-disk candidates inside the polygon, shrunk by `inset_ft`. Each candidate's radius is `max(w,d)/2 × spacing` from its sampled size.
- Each clump picks a row by `weight` among the rows allowed at that spot. `edge` means within `edge_band_ft` of the outline, `centre` means beyond it, `anywhere` has no limit.
- Clump size is drawn from `clump` [min, max], with ring distance set by `clump_spread`.
- `keep_proportions`: one t in [0, 1] lerps all three ranges. Otherwise each axis draws its own value.
- Holes reject centres. `fill` thins after a full sampling pass, using a per-plant hash, so the layout never reshuffles.
- The random stream is `hash(bed.id, seed, row.id)`. Keys are `row.id + ':' + n`.
- Output is the same for the same input. A row with weight 0 places nothing.
- Safety: at most 4,000 candidates tried per bed. The result reports `{plants, truncated}`, and the card shows truncation. Nothing hides it silently.
- Test `tests/test_twin_bed_scatter_js.py` (node run):
  - same input gives the same output
  - a fill change gives a subset of the same plants
  - edge, centre and anywhere bands; clump sizes; no overlaps
  - blockers, circles and holes
  - pins kept
  - a change to row B leaves row A's plants that do not touch B in place
  - weight 0, an empty mix and a concave polygon

### Task 3. Bed plants in the scene (Codex)

`static/twin/bed_plants.js`, called from `static/twin/twin_yard.js` (the `plants` and `furniture` parts):
- Gathers blockers and circles from the plan and runs `scatterBed` for each bed with a mix.
- High:
  - Up to 3 seed variants per row (`presetTree`, `standardTree`), cached by look, variant and mix revision.
  - Each plant is a transformed geometry copy of its variant, scaled to its size, with its own `seasonLeaf` hue.
  - In the viewer, each bed group goes through `mergeStatic`. Past 120 ft (`twin_tiers.js` `bedPlantCardFt`), it swaps to the Low card group.
- Low: card quads per plant, from the existing card bake per look.
- Imported rows: the furniture `loadModel` path, cloned and merged per bed.
- Object userData: `{kind:'bed_plant', pieceId: bed.id, bedPlantKey, plantAppearance, seasonKind, seasonPreset, seasonHue}`.
- Mix records load through a new `static/twin/plant_mix_watch.js` (mirrors `plant_watch.js`), and a mix change rebuilds only the beds that use it.
- `bake/geometry_key.js`: `plant_mixes` revisions, the same as Python.
- `sky/season_touches.js`: reads plant data from userData when there is no `yardPlantIndex`.
- Tests:
  - new `tests/test_twin_bed_plants_js.py`
  - updates to `tests/test_twin_plant_species_js.py` (if touched), the bake key parity test and the season test that covers `yardPlantIndex`

### Task 4. Library > Mixes (Codex)

`static/twin/library_page/plant_mixes.js`, tab wiring in `page.js`, `templates/` Library page, and `library.css`:
- Tiles, New, Rename, Duplicate, Archive, Show archived and `?mix=`.
- Row editor from `plant_mix_fields.json`, with a plant picker over presets, species and imported plants.
- Preview: a 12 × 4 ft rectangle and a kidney-shaped bed, a 6 ft figure, Seed and Shuffle.
- Cost readout per 100 sq ft, with an amber note above 150k triangles per bed.
- Flush on tab switch and page hide. A failed save keeps the edit.
- Run `python tools/build_tailwind.py` if classes change.
- Tests: new `tests/test_twin_library_mixes_js.py`, plus `tests/test_house_library_page.py` and `tests/test_twin_library_page_js.py`.

### Task 5. Editor and Argyle (Codex)

- Bed card Plants section (`static/twin/editor/selection_card.js` or `selection_fields.js`, whichever builds the bed card):
  - mix picker (None default), Edit mix link, Seed, Shuffle
  - plant count and triangles, and the truncated note
  - **Make editable plants**: one undo op writing `site.planting` entries and clearing `bed.plants`
- Library dock group "Mixes" (`static/twin/editor/library.js`): drag a mix onto a bed sets `bed.plants.mix`. Anywhere else shows "Drop a mix onto a bed."
- Server op for make-editable and for setting the mix and seed, in `services/twin_model_ops.py` through the existing site-item update path.
- Argyle (`services/agent_tools_v2.py`): set a bed's mix and seed, shuffle, make editable plants, and list mixes.
- Demo: `tools/demo_seed.py` adds an invented mix and a bed using it. `tools/demo_capture.py` adds shots `library-mixes` and `twin-bed-mix`.
- Tests: the bed card and op tests, the agent tool test, and `tests/test_demo_capture.py`.

### Task 12. Piece 1 look and hitch fixes (Gemini)

- Found in the task 6 browser check. Bed plants close up on High render as bare twigs while their shadows look leafy; match hand-placed plants of the same look.
- Card bake stalls one frame for 0.5-0.8 s (Low at load, High on first zoom-out past 120 ft); spread it over idle frames.
- `demo_seed.seed_bed_mix` publishes, so the viewer shot shows the bed; the `twin-bed-card` shot waits for the card instead of racing its re-render.

### Task 6. Piece 1: measure, look, review, land (Claude)

- Cost on the demo house, High and Low:
  - build ms per bed
  - draws, triangles and programs at close-up and default overview
  - the distance swap seen working
- Before/after pictures shown to the owner.
- `system_capabilities.md` entry and version bump.
- Then `land --piece`.

## Piece 2: No plant limits, plant cost readout (change 1)

### Task 9. No plant limits, plant cost readout (Codex; change 1)

- `services/twin_plan.py`: `planting` and `beds` leave `CAPS`; `normalize()` stops truncating them. Remove every count refusal on plants and beds: `make_bed_plants_editable`, `twin_director.py`, `local_ops.js`, the bed card's disabled button and its cap constant. Update `tests/test_twin_plan.py` and the cap tests to prove 1,000 plants round-trip.
- `view.plantStats()` in `twin_view.js`: placed (hand + bed), drawn now, near, far, triangles, draws, kept as running counts by the yard build and the distance swap.
- The plant look card (`editor/yard_look_cards.js`) shows the live plants line like the lawn's blades line.
- **Make editable plants** confirm shows the cost as a bed and as editable plants.
- `editor/slow_frame_guard.js` becomes generic: a list of cost sources `{id, label, share, detail, fixes:[{label, op|select}]}` built from live data and ranked by share. Lawn moves into a source with no behaviour change (its tests keep passing). A new Plants source offers *Lower fill on <bed> to N%* (estimated for the frame target like the lawn density) and Select for the three heaviest beds or hand-plant groups. Scene stays the catch-all.
- Tests: plan normalize, ops, bed card confirm, plantStats counts across the swap, the guard's source ranking, the lawn source unchanged, the plants fill estimate.

### Task 13. Piece 2: measure, look, review, land (Claude)

- Plant cost line and guard seen in the browser with a 1,000-plant yard. Version bump, `land --piece`.

## Piece 3: Cheap hand plants (change 1)

### Task 10. Shared, instanced hand plants (Codex)

- `twin_yard.js` hand planting path at High: one generation per (look, seed), shared with bed plant variants (`bed_plant_scene.js` cache and `bed_plant_metrics.js`).
- Viewer: copies of one generation draw as an `InstancedMesh` per material, with the season hue as a per-instance attribute; seasons (`sky/season_touches.js`) and bake still see each plant. The editor keeps per-plant pickable objects.
- The 120 ft card swap covers hand plants.
- New hand plants from the dock, the yard builder and Argyle pick one of their look's 3 shared variant seeds. Existing plants keep their seeds.
- `plantStats()` counts stay right through instancing.
- Tests: generation counts (300 plants over 6 looks = at most 18 generations when on shared seeds), draws per material, pick in the editor, seasons and bake parity, existing-seed look unchanged.

### Task 11. Piece 3: measure, look, review, land (Claude)

- 300 hand plants over 6 looks on the demo house at High: build ms, generations, draws, triangles, close up and default overview, before and after. Pictures to the owner. Version bump, `land --piece`.

## Piece 4: Hand edits inside a bed

### Task 7. Pick, Remove, Move, Make editable (Codex)

- Bed plant selection: highlight the plant and the bed outline. The card offers Remove, Move (gizmo), Make editable and Select bed. Delete and arrow keys work on it.
- Holes and pins are written on the bed through ops, each with undo.
- Every op that moves a bed polygon moves its holes and pins: local ops, group transform, mirror, Move to, clipboard.
- Reshaping the outline drops pins and holes left outside it, with a card note.
- **Restore removed plants** clears the holes.
- Argyle: remove and move a bed plant.
- Tests: the ops, transform carry-along and card behaviour.

### Task 8. Piece 4: review, look, land (Claude)
