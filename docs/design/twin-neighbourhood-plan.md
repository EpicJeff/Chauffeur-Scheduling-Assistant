# The neighbourhood: plan

Design: `docs/design/twin-neighbourhood.md` (approved 2026-12-11). Contract: `chauffeur/static/twin/neighbourhood/contract.js` + `chauffeur/tests/test_twin_neighbourhood_contract_js.py` (committed first; every job builds against it).

## Shared facts

- **Frame.** Mapbox decode gives east / south metres about the geocode (`house_map._fetch`, `y_coord_down`). The plan is feet, the street along x and the lot toward +y; three's z = -plan y. With the twin's front bearing F (`twin_site.site()['front_bearing_deg']`, the map's or the dial override) and a map vector (e, n) in metres (n = -south): plan x = (-e cos F + n sin F) x 3.28084, plan y = -(n cos F + e sin F) x 3.28084. This is the same rotation as `sky/look.js` `modelDirection`. A test proves that a feature due north lands where the sun at azimuth 0 points.
- **Anchor.** The centroid of the smallest map footprint covering the geocode (the one `street_bearing` picks) maps to the centroid of the plan's main building footprint, which is its first level outline turned by the building rotation and position. With no such footprint, the geocode maps to the lot centroid. Then **Shift surroundings** (plan feet) is added.
- **Kept files** beside the database: `house_neighbourhood_raw.json` (decoded tile features in geocode-local metres, plus the DEM grid in metres, the key hash and `fetched_at`; no address, token or lat/lon) and `house_neighbourhood_state.json` (shift, last error). Placement is recomputed from raw on each GET and cached in memory by (raw stamp, bearing, plan footprint and lot fingerprint, shift).
- **Elevation.** `mapbox.mapbox-terrain-dem-v1`, `https://api.mapbox.com/v4/mapbox.mapbox-terrain-dem-v1/{z}/{x}/{y}.pngraw`, z14, 512 px tiles where available. Height (m) = -10000 + (R x 65536 + G x 256 + B) x 0.1. Tiles cover a 1150 ft radius, which is 1 to 4 requests, each through `maps.check_usage_limits_and_spikes('vector_tiles', 1)`. The kept grid is resampled into plan feet at 12 ft steps out to `radius_ft` = 1100. Datum 0 = DEM at the anchor point.
- **Off-lot height** = `blendedHeight` (contract) over the yard rectangle = lot bounding box + 50 ft (`twin_yard.js` terrain `reach`).
- **Budget (high, 450 ft), revision 2.** Whole neighbourhood under 25 draws, 120k triangles and 1.5 ms; houses under 12 draws and 60k triangles; house build under 4 ms per slice; under 8 new programs. Low: under 15 draws, 50k triangles. No new uniforms or samplers in existing lit programs.

## Tasks

| # | Task | Maker |
|---|---|---|
| 1 | Contract: placed-neighbourhood schema, height decode, blend rule | Claude (done) |
| 2 | Server: DEM fetch, kept raw copy, metric compile + placement, routes, refresh, shift, revision | Codex |
| 3 | Geometry builders: terrain with blend and cover, roads, house shells, wood tree-card placement | Codex |
| 4 | Twin rendering: mount, materials and environment binding, skirt swap, tree cards, tiers, drawer UI | Gemini |
| 9 | Style read: twin captures + photos -> vision call -> validated style profile; plan-only fallback; Re-read style | Codex |
| 10 | Neighbour records from the profile: storeys, roof sections, front, openings, finishes, landscaping | Codex |
| 11 | Low-detail house builder + mount with library materials; retire shells; shrubs; front trees in cards | Codex |
| 5 | Piece 1: browser look (two demo styles), cost table, review, capabilities, version, land | Claude |
| 6 | Near woods as preset trees with seasons, wind, snow | Gemini |
| 7 | Birds that leave in rain (planting moved to task 10/11) | Gemini |
| 8 | Piece 2: look, cost, review, capabilities, version, land | Claude |

### Task 2: server (Codex)

Files: new `services/twin_neighbourhood.py`; `services/house_map.py` (expose a fetch that returns raw decoded features with house `height`/`min_height`/`type` and road `class`, without compiling; the legacy `neighborhood_layout` stays byte-identical in behaviour); `main.py` routes; `services/twin_site.py` only if the bearing job should share the fetch.

- `GET /api/house/twin/neighbourhood` returns the placed contract payload, or `{status, reason}` (`none`: no map key or no home, or never fetched and fetch not started; `fetching`; `unavailable`: last fetch failed, with a plain reason). The first GET with no kept copy starts the fetch in the background (one at a time, like `start_bearing_job`).
- `POST /api/house/twin/neighbourhood/refresh` starts a fetch and returns 409 while one runs. A failed refresh keeps the old copy.
- `PUT /api/house/twin/neighbourhood/shift` `{shift_ft:[x,y]}`, each within ±200 ft.
- `_house_twin_revision` gains `neighbourhood`, a fingerprint of the raw stamp, the shift and fetch status, so open twins reload it through the existing revision poll.
- Compile in plan feet:
  - Roads: width by class, with no clipping (the client drapes them).
  - Houses: the `footprint_lots` dedupe rule, area 30 to 1200 m², simplify 0.5 ft. Drop any whose centroid is inside the lot polygon or which overlaps the lot by 30% or more. Height comes from the map `height`, or else 10 / 19 ft by area (1600 sq ft). Roof is gable when area / minimum rotated rectangle is above 0.85 (`ridge_deg` is the long axis, in plan degrees), flat when the map height is above 40 ft, hip otherwise. `tone` is a stable hash of the outline, in 0..1. Address estimates follow the `address_lots` rules with `estimated: true`.
  - Cover: `terrain_shapes` kinds, clipped to radius and minus the lot.
  - Everything is clipped to `radius_ft`.
- Tests: `tests/test_twin_neighbourhood.py` (synthetic tiles and a DEM PNG, no network). Cover: frame and north, anchor and geocode fallback, shift, lot drop and overlap, roof choice, the datum, DEM decode, missing elevation, land cover and footprints, refresh 409, a failed refresh keeping the old copy, no address, token or lat/lon in the kept files, revision changes, and the payload validated by `contract.js` through node. Plus: `test_house_map.py`, `test_house_neighborhood.py`, `test_twin_map_bearing.py` and `test_auth.py` (the new GETs tiered like `/api/house/twin/stage`).

### Task 3: geometry (Codex)

Files: new `static/twin/neighbourhood/geometry.js`, pure THREE geometry builders, no scene and no materials.

- `terrainGeometry(data, plan, {rect, radiusFt, tier, edgeHeight})`: a ring mesh from the rect edge to the radius, finer near the rect (6 ft) and coarser out (24 ft). Heights come from `blendedHeight`, and a `color` attribute is set by cover kind.
- `roadGeometry(data, height)`: ribbons with mitred joints, unioned at junctions by draw order. Lifted 0.15 ft and draped at 12 ft steps.
- `houseGeometry(data, height)`: walls plus a plinth to the lowest ground point, and a roof (gable on the rotated rectangle, hip by inset, flat with a parapet). Two geometries, walls and roofs, with a `color` attribute from `tone`, and estimated houses paler.
- `woodCards(data, height, {radiusFt, tier})`: deterministic jittered points in wood polygons (one per 450 sq ft, capped at 6000 on high and 1500 on low), with height and scale.
- Tests: `tests/test_twin_neighbourhood_geometry_js.py`, covering heights continuous at the rect edge, triangle counts within budget on a dense fixture, no NaN, roof kinds, determinism, and the cap.

### Task 4: rendering (Gemini)

Files: new `static/twin/neighbourhood/view.js`; `twin_view.js` (mount, reload on revision, setStage); `twin_yard.js` (skip the skirt when a neighbourhood is mounted: a `stage.neighbourhood` flag in `yardPartKeys` terrain key); `templates/house_twin.html` + `stage_settings.js` (drawer: status line, missing parts, **Refresh map**, Shift x/y with save and reset); Tailwind rebuild.

- Materials: `MeshStandardMaterial` with vertex colours and no maps, one each for terrain, roads, walls and roofs. They join the existing environment bindings (haze, cloud shadow, weather surface, seasons for cards). `receiveShadow` and `castShadow` are false. They are excluded from the bake and the reflection probes unless measured to be cheap. They are hidden with `distantGround` in wireframe. Window bands go on walls through a small `onBeforeCompile` stripe in their own program.
- Tree cards: instanced crossed quads with an alpha-tested canopy texture rendered once from an existing preset tree. Seasons tint them.
- Tiers: low has no window bands and uses the low card cap. Nothing past the stage radius draws. The stage default radius becomes 450 ft when ready (`twin_stage.default_stage` + `stage_settings.defaultStage`, override kept).
- Mount never waits on the fetch, and a failed or absent neighbourhood leaves today's stage.
- Tests: `tests/test_twin_neighbourhood_view_js.py` (mount, unmount, no skirt with a neighbourhood, skirt without, draws and programs counted) and a Chromium `tests/test_twin_neighbourhood_live.py` on the demo house with a synthetic neighbourhood (sloped DEM, a street, 20 houses, a wood). Shots: overview, building focus, street eye level, night, rain, snow. Plus the cost table.

## Revision 2 (owner, 2026-12-11): neighbours in the twin's style

Order: 9 and 10 can share one job (both server); 11 after them. Task 3's `houseGeometry` and task 4's wall/roof shell materials and window stripe are retired by 11.

### Task 9: style read (Codex)

Files: new `services/twin_neighbourhood_style.py`; `services/twin_neighbourhood.py` (kept `house_neighbourhood_style.json`, recompile key includes the profile hash); `main.py` route `POST /api/house/twin/neighbourhood/style` (renders like `twin_director.critique`: 1 to 4 base64 PNG, at most 4 MB each, camera labels) and `GET` of the current profile; client `static/twin/neighbourhood/style_read.js` (captures `front`, `rear` and two corner cameras through `view.capture` with the neighbourhood hidden; posts; runs once when a neighbourhood first becomes ready with no profile, and from the drawer's **Re-read style**).

- Prompt: architectural style analyst; images = household house photos (`twin_store.source_images`, newest first, capped like the director) then renders; text = plate heights, roof pitches and overhangs, footprint area, storeys, kit wall and roof materials (id, name, kind, colour).
- Call: `model_pools.call_pool_json('twin', ..., strict_json=True, max_models=1, thinking_level='low')`, `twin_cost.require_clear()` first, `twin_cost.record('neighbourhood-style', usage, run)`.
- Profile schema (all clamped): `style` (string, 40 chars), `storeys` {1,1.5,2: weights}, `roof` {gable, hip, cross: weights}, `pitch` [lo, hi] in 3..14, `overhang_ft` 0.5..3, `cladding` [{material, weight}] 1..3 kit wall materials, `wall_colours` 3..5 hex, `trim_colour` hex, `roof_colours` 2..3 hex with `roof_materials` 1..2 kit ids, `window` {width_ft, height_ft, spacing_ft, grids bool}, `garage` front|side|none, `stoop` 0..1, `shrubs` 0..1, `front_trees` 0..2, `source` vision|plan.
- Plan-only fallback with the same schema, from the main building's roof and materials. Used when no model, no budget, the call fails or validation fails (reason kept for the drawer).
- Never triggered by plan edits.
- Tests: `tests/test_twin_neighbourhood_style.py` with a fake pool: valid answer kept, every field clamped, unknown material ids dropped to fallback, plan-only fallback, cost recorded, render validation, no re-run on revision change, kept file holds no address or token.

### Task 10: neighbour records (Codex)

Files: `services/twin_neighbourhood.py` (compile). Each house in the payload gains `storeys`, `plate_ft`, `sections` (twin roof sections in the house's local frame, from `twin_blocks.blocks` + `twin_roof_derive.derive_roof` on a synthetic one-level building of the outline; fallback to a single rectangle section on failure), `front` (edge index facing the nearest road), `openings` [{edge, at_ft, width_ft, height_ft, sill_ft, kind: window|door|garage}], `stoop` (rect or null), `cladding`, `wall_rgb`, `roof_material`, `roof_rgb`, `trim_rgb`, `shrubs` [[x,y,r]], `trees` [[x,y,h]]. Seeded by feature id + profile hash. Contract (`contract.js`) and its test updated first by me.

### Task 11: builder and mount (Codex)

Files: new `static/twin/neighbourhood/houses.js` (pure geometry per material key, roof surfaces via `twin_roof.js` `planes`/`sectionHeight`, overhang + fascia, inset opening quads with trim border; low tier drops trim and non-front openings); `view.js` (materials from the twin's kit/library through the existing material path with `vertexColors`, merged per material, sliced build, shrubs instanced, trees appended to the woods cards); retire wall/roof shells; drawer **Re-read style** + profile line (style name, source).

## Revision 3 (owner, 2026-12-11): the twin's own houses, decimated

Server work (tasks 2, 9, 10), terrain, streets and the drawer stay. `houses.js` stays as the far-ring shell builder. Gemini is out until Sun 13 Dec 22:13, so Codex implements 12 to 15. The manager does every Chromium look.

### Task 12: types and bake (Codex)
Files: new `static/twin/neighbourhood/types.js` (cluster, type plan, fit, palette), new `bake.js` (`buildTwin` exterior, slot collapse, weld and simplify to LOD A/B). Tests `tests/test_twin_neighbourhood_types_js.py`, `tests/test_twin_neighbourhood_bake_js.py`. Measure `buildTwin` ms per type on the demo kit. **Gate:** the manager posts source/LOD A/LOD B pictures to the owner before 13 starts.

### Task 13: batched draw and LOD (Codex)
`view.js`: BatchedMesh per slot, instance matrices and colours, LOD by distance, far-ring shells from `houses.js`, lit glass, disposal. Budgets asserted on the dense fixture (high and low).

### Task 14: build scheduling (Codex)
Types built under the 4 ms slice rule (idle frames, worker or IndexedDB cache, whichever meets it per task 12's numbers). Never during a gesture. Report the first-view total.

### Task 15: plants (Codex)
New `plants.js`: tree and shrub variants from the twin's presets, decimated and instanced, with seasons. Replaces the dome shrubs and the card front trees.

### Task 16: look, cost and land (manager)
Chromium looks on both demo styles, high and low; cost table; capabilities entry; review; land piece 1.

## Revision 4 (owner, 2026-12-12): houses from style kits

Piece 0 lands first: task 18 (near ring from the lot edge, budget cap), then capabilities wording, bump, final review, `land --piece "Streets, land and first neighbours"`. Gemini is out until Sun 13 Dec 22:13, so Codex implements; the manager writes contracts and does every Chromium look. Tasks 14 (worker) and 15 (plants) carry over: 14 into piece 1, 15 into piece 3.

### Task 18: near ring from the lot edge (Codex)
`view.js` / `houses.js`: distance to the lot rectangle, `NEAR_MAX` cap from the dense measurement. Piece 0.

### Task 19: vocabulary audit (manager)
What the generator and editor already do for each vocabulary item (roof kinds, chimney, split cladding, shutters, materials); writes the exact file list for task 21.

**Audit result (2026-12-13).**

| Item | Today | Task 21 does |
|---|---|---|
| Gambrel | Missing. Roof height is already the *minimum of the section's planes* (`twin_roof.js` `planes`), and a gambrel profile is convex, so it is two extra planes per long side, not a new solver. | Section modifier `gambrel: {break_ft, lower_pitch}` on kind `gable` (the break is the height above plate where the steep lower slope meets `pitch`). It is not a new kind, so the ~20 `kind in ('gable','hip')` checks stay valid. `planes()` adds the lower planes; `gableEnds` builds a pentagon (min of planes) instead of a triangle; and the editor Roof card gets "Gambrel" with Break height and Lower pitch fields. |
| Saltbox | Expressible today: a gable with per-side `pitches` (planes, editor `local_ops.js` 1290-1333, `transform_caps.js` 357), plus a rear one-storey block whose shed continues the long slope. | No new roof kind. Task 24 composes it. Task 21 adds a test that a gable with an asymmetric `pitches` and a matched rear shed meet without a step. |
| Chimney | Missing. Porch fireplaces exist (`porch_fireplaces.js`) but have no stack. | New building piece `chimneys: [{id, at:[x,y], size_ft:[w,d], top_ft (above the highest roof under it), material, cap}]`, with server validation and edit fields (`services/twin_edit.py` field table, `twin_plan.py`), and generator geometry (box plus cap, one merged mesh per material; no roof cut, because the box is hidden inside). Editor add, select, edit and delete come from the place tool and the cards. |
| Split cladding | Missing. Wall faces carry one outside material (`w.faces[side]` -> `surfaceRef`, `twin_generator.js` ~2452). `base` is the foundation slot, not a band. | Wall field `cladding_split: {height_ft, material}`: the lower band from the wall bottom to height_ft takes `material`, and the face material is used above it. A level-level default gives brick to the sill on every outside wall. Geometry splits the outside face quad at height_ft; openings cut both bands. Editor: a Wall card row "Lower cladding" (material plus height). |
| Shutters | Missing (openings carry `width, sill, head, kind, panels, at`; `twin_edit.py` 14). | Opening field `shutters: null|{style:'louvred'|'panel'}`, using the `trim` slot colour unless the person overrides it. Geometry: two thin boxes beside the casing, merged per material. Editor: the Window card toggle and style. |
| Asphalt shingle, clay tile, lap siding | Missing. The library (`twin_library/manifest.json`) has red brick, stacked stone, plaster, wood planks, and generated `standing_seam` / `board_and_batten`. | Add Poly Haven CC0 entries: one asphalt-shingle roofing texture, one clay roof tile and one painted lap-siding texture (1k, colour-map driven like brick). Pick the ids from polyhaven.com at job time and check the licence. They are reachable in Library > Materials, so a person can use them on their own house. |
| Window grids | Not in the generator. | Out of piece 1 unless the gallery needs it; kits carry `grid` and builders ignore it until then. |

**Files for task 21:**
- `static/twin/twin_roof.js`, `static/twin/twin_generator.js`, `static/twin/editor/cards.js`, `static/twin/editor/local_ops.js`, `static/twin/editor/selection_fields.js`, `static/twin/editor/place.js`;
- `services/twin_edit.py`, `services/twin_plan.py`, `services/twin_model_roofs.py` (carry `gambrel`), `services/twin_reads.py` (roof read keeps `gambrel`);
- `twin_library/manifest.json`;
- tests: `tests/test_twin_roof_gambrel_js.py`, `tests/test_twin_chimney_js.py`, `tests/test_twin_cladding_split_js.py`, `tests/test_twin_shutters_js.py`, plus server-edit cases in `tests/test_twin_edit.py`.

### Task 20: kit schema and contract (manager)
`static/twin/neighbourhood/kit.js` contract: kit JSON shape, `kitProblems(kit)`, seeded `houseFromKit(kit, footprint, seed)` record shape; tests `tests/test_twin_neighbourhood_kit_js.py`.

### Task 21: vocabulary as editor pieces (Codex)
Gambrel and saltbox roofs, chimney, split cladding height per wall, shutters; asphalt shingle, clay tile and lap siding CC0 library materials. Each with add/select/edit/delete in the twin editor.

### Task 22: library kits and gallery (Codex + manager)
About 24 kits in `static/twin/neighbourhood/kits/`; gallery capture renders every kit; manager judges and posts.

### Task 23: style read returns a kit mix (Codex)
Server style read returns kit weights + palette hints; plan-only fallback mix; drawer mix editor (hand path).

### Task 24: types built from kits (Codex)
`types.js` builds type plans from kits, replacing the `massedPlan` archetypes. Budgets as revision 3.

### Task 14 (carried): geometry worker and cache (Codex)
### Task 25: looks, cost and land piece 1 (manager)
Demo house with real massing; looks on demo and the owner's house; capabilities; review; land.

## Revision 5 (owner, 2026-12-13): volumes and photo-read styles

Pieces 0 to 3 have landed: piece 0, "Starter style kits", and "24 house styles and the style mix". Task 25 is split into the closing tasks of pieces 4 and 5. Gemini is back on Sun 13 Dec at 22:13 for reviews and visual work; until then Claude reviews Codex work.

### Task 26: kit v2 contract (manager)
- **`kit.js`:**
  - `KIT_VERSION 2`, `VOLUME_ROLES`, and the `volumes`/`compositions` schema in `kitProblems`;
  - `upgradeKit(v1)` turns a v1 kit into one composition;
  - `houseFromKit(kit, outline, seed)` takes the real outline;
  - `outlineRects(outline)` cuts a rectilinear L, T or U outline (at most 12 points after 1 ft simplification) into rectangles;
  - `fitComposition(comp, outline, key)` keeps area within ±15%, frontage within ±10% and a step-out of at most min(8 ft, 20% of depth);
  - `volumeProblems(spec)` checks overlap after placing, attachment and tolerance.
- **The spec** gains `volumes`, each with a rect, role, storeys, roof, `floor_ft` and `side_entry`.
- **Audit:** how a level elevation offset works today (`twin_generator.js` levels), which decides whether `floor_ft` becomes a level elevation or a second building.
- **Tests:** `tests/test_twin_neighbourhood_kit_js.py`, extended.

### Task 27: volumes into twin plans (Codex)
- **`types.js`:**
  - passes `f.outline` to `houseFromKit`;
  - `blocksFromSpec` and `specPlan` build one section per volume at its own plate and level, garage doors on the garage volume's street or side face, and porches on the face of the volume they name;
  - the type signature includes the composition.
- **Generator follow-ups from task 22:** S3 `>= .6D-.25` is superseded if the side-part threshold goes; N1 to N5.
- **Tests:** `test_twin_neighbourhood_types_js.py`, the view and bake gates, the dense budgets (High 350k, Low 50k realistic).

### Task 28: 24 kits as compositions, gallery (Codex + manager)
- Each kit gets 1 to 4 compositions in its own idiom. Examples:
  - ranch with an end garage stepped forward;
  - cape with a breezeway;
  - split-level with a raised wing;
  - colonial with a set-back side wing.
- A distinctness test.
- I judge the gallery: 3 seeds each, with the map outline drawn.

### Task 29: composition editor (Codex)
- The drawer kit card shows each composition as a small plan.
- Volume rows (role, storeys, roof form, setback, width) can be edited, added and removed, and are saved on the household's own copy of the kit.
- Never overwritten by a read.

### Task 14 (carried): geometry worker and cache (Codex)

### Task 30: looks, cost and land piece 4 (manager)
- Looks: the demo street and the owner's house, the wrap porch forced on, the map outline against the house, and the dark neighbours on the owner's plan.
- The cost table and Low headroom.
- A new capabilities entry with the bump.
- Review, then `land --piece "Houses with real shapes"`.

### Task 31: photo reader into kits (Codex)
- `services/neighbourhood_kit_read.py`: structure and detail through `house_photo_structure.py`, then a code mapping to kit v2.
- A route to add a street photo; the kit joins the mix with an edit card.
- Recorded-read fixtures from public-domain images, and replay tests.
- Metered as `neighbourhood-style`.

### Task 32: library re-read from public-domain photos (manager + Codex)
- 2 or 3 HABS or Commons public-domain or CC0 photos per style. Each URL and licence goes in the kit's `source`.
- Reads are merged into ranges, then hand-checked in the gallery and side by side with the photos.
- The photos are never committed.

### Task 33: looks, cost and land piece 5 (manager)

## Revision 6 (owner, 2026-12-13): styles as traced template plans

Tasks 28 and 29 are superseded (28's work is committed as 59c0232f and retired in task 39). Task 30 becomes task 40. Pieces 5 to 7 keep tasks 31 to 33 and 15, with the reader writing template plans.

### Task 34: template contract (manager)
- `static/twin/neighbourhood/templates.js`: the template header schema (`class`, `frontage_ft`, `depth_ft`, `street_face`, `stretch: {x: [ft...], y: [ft...]}`, `optional: [{id, chance, elements}]`, `source: {kind, url, licence, era, note}`), `templateProblems`, `stretchPlan(plan, header, sx, sy)` (walls, openings, roof sections, porches and chimneys move at stretch lines; openings keep sizes; windows re-spaced; ±25%), `pickTemplate(templates, outline, key)` (class, aspect, area ±15%).
- Audit first: which plan records a template needs (dormers, cross gables, porches and options, awnings, chimneys, garage doors, cladding split, shutters) and how each moves under a stretch.
- Tests: `tests/test_twin_neighbourhood_templates_js.py`.

**Proof first (owner, 2026-12-13).** Tasks 35 and 36 now prove one plan before any scaling: task 41 sources one 1990s suburban house against the quality bar, task 42 traces it and shows it in the editor, beside its photo, stretched and on the street. Task 35 (all styles) and the rest of 36 wait for the owner's verdict on task 42.

### Task 41: one source, scored (Claude job)
- 1990s suburban: up to 3 candidates (OSM footprint + Commons photo), each scored on the six lines of the quality bar; recommend one. Report only.

### Task 42: one template end to end (Codex, then manager)
- `stretchPlan` over every coordinate field; `tools/neighbourhood_template.py`; the chosen source traced as one template; the template opens in the editor through the normal house path; tests that it normalizes, bakes and stretches to 0.8x and 1.2x frontage without an opening, dormer, chimney or porch crossing a stretch line.
- Manager: render beside the photo, at both stretches and on the demo street; `em.py show`; owner verdict.

### Task 35: sources (Claude job, then manager)
- After task 42 is accepted. Per style, 3 to 5 sources meeting the era rule (at least 60% 1980 to today, about 25% 1960 to 1980, at most 15% older): OSM footprints from post-1980 subdivisions, Commons PD/CC0/CC-BY photos, US government designs; older from PD plan books and HABS. URL, licence and era each. Styles with no modern source flagged. Style list rebalanced (default weights; up to 4 modern styles added: transitional, builder craftsman revival, modern prairie, 2000s two-storey).
- Output: `work/sources.json` (in the build folder), then the owner sees the era split.

### Task 36: template helper and first style end to end (Codex)
- `tools/neighbourhood_template.py`: writes standard plan records from a traced description (footprint polygon, levels, roof sections and dormers, openings per wall, porch, chimney, garage), validated by `services.twin_plan.normalize`.
- First style: 1990s suburban, 3 templates from task 35 sources. Gallery beside sources (manager).

### Task 37: neighbours built from templates (Codex)
- `types.js`: `houseTypes` picks templates through the kit, stretches, applies optional elements and palette; `specPlan` no longer reached. Bake and view unchanged.
- Tests: types, bake quality gate on every template, view budgets, hand-made parity.

### Task 38: author all styles (Codex, batches of 6 styles; manager gallery per batch)
- Footprint variety and dormer tests per style.

### Task 39: Edit in the editor, and retire the volume path (Codex)
- Audit how the editor loads a document; the style card's "Edit in the editor" opens a template as a scratch house; Save writes a household copy of the style.
- Remove `specPlan`, compositions, union-wall bands and the `neighbourhoodType` generator gates; hand-made parity.

### Task 14 (carried): geometry worker and cache (Codex)

### Task 40: looks, cost and land piece 4 (manager)
- Demo street and the owner's house in the owner's views; cost table; Low headroom; new capabilities entry with the bump; review; `land --piece "Houses from real plans"`.

## Revision 7 (owner, 2026-12-14): best fit, land the suburban plans

Garage bays are dropped: no grown parts. Each lot takes the best-fitting plan (design, "Best fit, no growing").

### Task 44: best-fit picker (Codex)
- `templates.js` `pickTemplate`: deterministic best fit; the area gate becomes a ranking term; clamped stretch when no plan reaches the footprint; `null` only for footprints too small for every plan. Return `clamped` and `overflow`.
- `types.js`: counters unchanged; tests in templates, types and view.

### Task 45: looks, cost and land piece 4a (manager)
- Demo street and the owner's house, High and Low; cost table; capabilities entry and bump; review; `land --piece "1990s suburban houses from real plans"`.

### Task 46: Neighbourhood switch (Codex, ships first)
- Off by default, per device (`chf.twin.neighbourhood`); viewer strip button and editor view-panel row; off never mounts or fetches; on/off repeatable; `?neighbourhood=1|0` test override. Test `tests/test_twin_neighbourhood_switch_js.py`.
- Then the manager: live look on/off in viewer, editor and wall panel; capabilities entry and bump; review; `land --piece "Neighbourhood switch"` (carries the reviewed template work, tasks 36-37).

### Task 49: neighbour finishes keep their colour on downloaded maps (Codex)
- Fault: tints divide by the catalogue swatch, but a downloaded base-colour map shows its own, darker average. White plaster reads mottled brown-beige and dark accents nearly black.
- `manifest.json` gains `mean_color` per Poly Haven material; `materialFor`, `houses.js`, `batch.js` and `view.js` use it as the tint reference while the map is attached, and correct colours when a map arrives late. Household looks and all bake keys stay as they are.
- Also: validate `accent_finishes` paths at template load. Tests in houses, batch, view and templates.
- Then the manager: captures with the real maps, bump, review, `land --piece`.

### Task 50: raised ranches, and floors that keep their own colour (Codex)
- `batch.js`: porch floors, decks and steps show their material's own colour instead of the lot's wall colour, as the same material does on a household house. Columns, bases and accents keep today's rule. Household bake keys stay as they are; no extra draw where the material already has a batch.
- Templates `raised_ranch_b` (box with an overhanging upper storey, entry at a landing between floors), then `raised_ranch_a` (projecting bays, pent roof over the garage), traced from the sourced photos and OSM outlines. An angled bay that cannot be roofed cleanly is built square.
- Tests: batch, templates, and a check that each raised entry has steps reaching it with no gap under the landing.
- Then the manager: captures with the real maps, cost, bump, capabilities, review, `land --piece "Raised ranch houses"`.

### Task 51: mid-century houses (Codex)
- Templates `mid_century_a` (one-storey Eichler: flat wings either side of an open front gable over a glazed entry court) and `mid_century_b` (two-storey flat-roofed box, projecting upper storey, window walls on both floors), traced from the sourced photos and OSM outlines into `kits/mid_century.json`.
- Existing plan features only: exposed beam ends, the outside stair or the pergola are listed as omissions if no feature expresses them.
- Tests: the usual template gates, plus the open gable and glass wall seen from the street (`a`) and the projecting storey and full-width window walls (`b`).
- Then the manager: captures with the real maps, cost, bump, capabilities, review, `land --piece "Mid-century houses"`.

### Task 52: garage on the downhill side (Codex)
- On a sloping lot, a house whose map outline fits about equally plain or mirrored (errors within .05) takes the orientation that puts its garage door on the lower ground. An outline that clearly fits one way keeps it. Flat ground, no garage or less than 1 ft of difference changes nothing.
- `types.js`: a pure helper beside `fitHouse`, and `houseTypes(records, {height})`; `view.js` passes the ground sampler. An edited slope must refresh the choice.
- Tests in types, batch and view: both slope directions, rotated and clockwise lots, a shared type on opposite slopes, a kit volume house with a garage.
- Then the manager: before and after on the same slope, bump, capabilities, review, `land --piece "Garages on the downhill side"`.

### Task 53: ranch and colonial houses (Codex)
- Templates `colonial_c` (1984 two-storey builder colonial: six shuttered bays, columned portico with a roof rail, garage wing 7 ft forward) and `ranch_b` (1965 one-storey brick L: front gable, long side gable, corner entry), traced from the sourced photos and OSM outlines into their kits. One piece, two kits.
- Tests: the usual template gates, plus window and shutter alignment, the portico and garage step (`colonial_c`), and the corner entry and roof joins (`ranch_b`).
- Then the manager: captures with the real maps, cost, bump, capabilities (with the two wording fixes left from task 52's review), review, `land --piece "Ranch and colonial houses"`.

### Task 54: shingle cottage and pueblo houses (Codex)
- Templates `shingle_cottage_b` (2001 two-storey: garage under a recessed balcony, entry between floors, two nested front gables, bay on both floors) and `pueblo_a` (2003 one-storey: flat roofs behind parapets at three heights, timber lintels, faceted curved bay), traced from the sourced photos and OSM outlines into their kits. One piece, two kits.
- `pueblo_a` first proves a parapet with existing plan features (flat section inset to the wall's inner face, wall taller than the roof). If that fails, the shingle cottage lands alone and the parapet comes back as its own design question.
- Tests: the usual template gates, plus balcony, stair and roof order (`shingle_cottage_b`), and parapet height, roof closure and lintel openings (`pueblo_a`).
- Then the manager: captures with the real maps, cost, bump, capabilities, review, `land --piece "Shingle cottage and pueblo houses"`.

### Task 55: Cape Cod and Dutch Colonial houses (Codex)
- Templates `cape_cod_a` (1937, one and a half storeys: steep side gable, two gabled front dormers, recessed centre entry, ridge chimney) and `dutch_colonial_a` (1925: side gambrel with a wide shed dormer, bracketed entry hood, one-storey side wing with a roof deck), traced from the sourced photos and OSM outlines into their kits. One piece, two kits. First traced house with a gambrel.
- The street bake keeps the head-frame strip of a window it draws, so the vent in `craftsman_c`'s left cross gable has no slit at its head.
- Tests: the usual template gates, plus dormers clear of the ridge and closed to the roof (`cape_cod_a`), gambrel break, dormer and roof rail (`dutch_colonial_a`), and a street ray across the vent's head (`craftsman_c`).
- Then the manager: captures with the real maps, cost, bump, capabilities, review, `land --piece "Cape Cod and Dutch Colonial houses"`.

### Task 56: Tudor and bungalow houses (Codex)
- Templates `tudor_revival_a` (1931: steep side gable, tall front cross gable, projecting brick entry gable, tall end chimney) and `bungalow_a` (1922: low side gable, wide shed dormer, open gabled porch on two round columns). Same tests and landing as task 55.

### Task 57: farmhouse and foursquare houses (Codex)
- Templates `farmhouse_a` (1895: upright front gable over cut-away corners, side wing sweeping down over the entry porch) and `foursquare_a` (1900: brick cube, hip roof with a hipped dormer, full-width front porch). Same tests and landing as task 55.

### Task 62: transitional houses (Codex)
- New kit `transitional` (25th style). Templates `transitional_a` (2021: side gable crossed by a tall front gable, full-width hipped porch) and `transitional_d` (2025: three stepped low-hip bays, stone porch piers, front garage). Tests as task 55, plus the kit roster and a distinct massing. The manager makes the thumbnail, captures, capabilities and landing.

### Task 63: prairie houses, new and old (Codex)
New kit `modern_prairie` with `modern_prairie_a` (2022, Denver, reference-only photo), and `prairie_a` (1913, Portland, CC BY-SA photo and OSM outline) as the first traced house of the existing `prairie` kit. The two Arizona sources are one-storey hipped ranches and are not used. Both houses also get light files. Same tests as task 62 plus `light_files` and `low_houses`. Lands as piece "Prairie houses".

### Task 64: saltbox house (Codex)
- Template for the existing `saltbox` kit, from the DOE Devens 2012 house. Needs an open-licence outline first.

## Revision 8 (owner, 2026-12-27): woods and plants first

Design: revision 8 of `twin-neighbourhood.md`, approved by the owner in the chat. Order: 58, 59, 60, then 56, 57 and the other library houses, 61, 39, 31 to 33. Task 15 is replaced by 58 to 61.

### Task 58: woods look check (Codex, then manager)
New `static/twin/neighbourhood/plants.js`: looks, placement, one shared atlas baked from the yard's own preset trees, one instanced card draw. Replaces the code-drawn canopy in `view.js` and `woodCards` in `geometry.js`. Tests: `tests/test_twin_neighbourhood_woods_js.py`. The manager captures old beside new and the owner judges it before task 59.

### Task 59: woods, full (Codex)
Real trees near the lot on High and Max with the size-on-screen swap, wood floor tint, mix from the household's trees or latitude, the Woods row in the Neighbourhood settings, budgets and frame time. Lands as piece "Woods".

### Task 60: front yards (Codex)
Front trees from the same looks, foundation shrubs as models near and cards beyond, clear of doors, steps and garage doors. Lands as piece "Front yards".

### Task 61: birds (Codex)
As first designed, after the library houses. New `static/twin/neighbourhood/birds.js`, tests `tests/test_twin_neighbourhood_birds_js.py`.

- One instanced draw of plain dark birds made in code, 14 on High and Max, 10 on Medium, 6 on Low and Baked, half in winter. Two thirds circle over the woods, the rest perch on neighbour roofs and treetops and change places now and then. Never over the lot.
- They leave when rain or snowfall starts and at dusk, and come back after 60 dry seconds or in the morning. Reduced motion shows perched birds only. Viewer only.
- Nothing in a bake changes. No shadows, textures or timers; no work when none is there.
- Manager: look from the default view, the yard and the street, a perch close up, rain start and stop, dusk, and frame cost. Lands as piece "Birds".

## Revision 9 (owner, 2026-12-28): every house uses a traced plan

Design: revision 9 of `twin-neighbourhood.md`, approved by the owner in the chat. Task 65 is done as the tasks below. Contract, written first: `static/twin/neighbourhood/light.js` (file format, loader, `lightBake`) and `tests/test_twin_neighbourhood_light_js.py`.

No plan has optional record groups today, so the files carry none and the tool refuses a plan that has them.

### Task 65: the light house tool and its 39 files (Codex)
`tools/neighbourhood_light.py` (with its builder in `tools/neighbourhood_light_builder.mjs`) writes `static/twin/neighbourhood/light/<id>.bin`. `tests/test_twin_neighbourhood_light_files_js.py` fails on a missing, stale or extra file, an unplaced opening, a hole in a wall or a budget overrun. Fixes the unplaced windows, the strip at `transitional_a`'s garage hip, the sliding door bar and the houses that keep too many wall triangles.

### Task 66: every lot gets a plan, light beyond the nearest (Codex, then manager)
`types.js`: borrow order (own style, the mix, any style), then the closest plan shrunk to 80% at most; the type cap applies to volume types only. `view.js`: full bakes for the nearest 12 within 100 ft, light files for every other traced lot, plain shells for the rest; front yards follow the new houses. `drawer.js`: styles without plans say so. Then the manager: the white specks, captures, frame time on a quiet PC, bump, capabilities, review, `land --piece "Every house on the street is a real house"`.

### Task 67: Low and Baked (look check first)
One vertex-coloured batch and one glass batch from the same files. The owner saw the pictures on 2026-12-29 and said yes.

Build: `low_houses.js` merges the planned light files into two ordinary meshes (flat colour, lit windows). `types.js` picks the same house for a lot at every tier. `view.js` adopts the merged houses once, in place of the plain shells, with the light file retry the higher tiers use. Colours come from the catalogue, so Low downloads no house textures. Budgets on Low: houses 40,000 triangles, whole neighbourhood 80,000 and 15 draws, plants counted. Tests: a new `tests/test_twin_neighbourhood_low_houses_js.py`, plus the types and view gates. The four nits from the landing review of task 66 and the kit retry go in the same change. Then the manager: captures on Low and, if a demo bake can be made, on a real Baked page; bump, capabilities, review, `land --piece "Real houses on Low and Baked"`.

### Task 68: woods trees blend with the yard's own trees (Codex, then manager)
Owner, 2026-12-29: woods trees look satiny and flat and stand out from trees placed in the editor; use the same technique as the Baked tier's plant cards.

- One lighting source: the plant card light (parameters, leaf normal, crown self-shadow, fill, back light, sheen, edge-on fade) moves from `baked/plants.js` to a small shared file. The yard's Baked shader text and program key stay exactly as they are, pinned by a test.
- A woods surface atlas (leaf normal and openness, linear) beside the colour atlas, same tiles, read back from the woods' own renderer so all views on the page still share it. The colour atlas does not change.
- The woods keep their own material, so snow, wind, haze, clouds, seasons and the live sun shadow keep working. Sun and fill come from the live scene in the shader, on every quality.
- Trees deep in a stand lose sun low on the crown, from the distance to the wood's edge.
- Limits: 1 draw, 8 of 16 texture units, 16 vertex attributes, no work per frame.
- Manager: before and after beside the same preset placed in the yard (default view, yard, street, wood edge, sun in front and behind, four seasons and snow; High, Low, Baked), near model brightness set again, frame time, then the owner sees the pictures before landing. Lands as piece "Woods trees match the yard".

### Task 69: yard trees on Low: leaf shading and right snow (Codex, then manager)
Owner, 2026-12-29: "yes, next". On Low a planted tree is two crossed pictures with one up-facing normal, so it shades flat and snow turns the whole tree white. Give the yard's own cards the shading the woods got in task 68.

- **Scope:** plain Low only: placed trees and shrubs, bed plants, the viewer and the editor. Medium, High and Max keep their far cards; Baked keeps its pictures, cache keys, shader text and program keys.
- **Surface picture:** the bake that makes a Low card also captures the leaf normal and openness (`captureSurface`), 512 x 512 with mips for a deciduous look, 256 x 512 for an evergreen: about 1.4 and 0.7 MB. No shadow caster. The colour picture stays as it is today (the ordinary leaf bake, not Baked's), as in the woods.
- **Keys:** a card is one of three kinds: plain, live (Low) or baked. Kind goes in every cache key and in the rule that drops cards of the wrong kind, so changing quality never shows one kind in place of another.
- **Shader:** `patchWoodCardLight` splits into the shared live-light part and the woods-only part (tile lookup, stand shade). The woods program text must not change. Yard cards use the shared part with their own atlas lookup and no stand shade. The snow block in `weather_surface.js` serves both. Bound through `seasons.js` like every other card patch, one constant patch and one stable uniform per picture.
- **Limits:** 16 vertex attributes, 15 varying rows, one more texture unit than today's Low card, same draws, no work per frame.
- **Fallback:** no surface picture (no renderer, or its bake failed) means today's plain card, never a failed yard.
- **Weak chips:** the wall panel class keeps today's cards until the owner's panel has been measured. The address `plantlight=1` or `plantlight=0` forces either way; the panel test saves which one ran. So both sides are measured on one release, with the same scene. Turning it on for the panel is a one-line follow-up.
- **First commit** also fixes the two tests named in the ledger (nested capture wait, varying census comma lists).
- Manager: before and after on Low (default view, yard, street, one tree close up; four seasons, snow, rain, night), bake time and memory per look, flicker in a slow orbit in snow, frame time on the desktop, the switch between Low, High and Baked. Owner sees the pictures before it lands. Lands as piece "Yard trees on Low".

### Task 70: snow down the whole crown, and live far trees on Medium and High (Codex, then manager)
Owner, 2026-12-29: yes to the snow follow-up. Low's yard trees hold snow mostly at the top, where High is even from top to bottom; Medium's, High's and Max's distant yard cards still turn white in snow.

- **Low:** live yard cards use the cluster snow Baked's plants got in v2.499.1261 (`PLANT_CLUSTER_SNOW_GLSL`): snow on the upper side of each leaf cluster, measured against a blurred copy of the same surface picture. One more texture read, only in snow. No new texture.
- **Medium, High, Max:** the far cards of placed trees, shrubs and bed plants become live cards under the same rule as Low (not on weak chips, `plantlight=1|0` forces it). Near plants, the switch distance and Baked do not change.
- **Limits:** 16 texture units, 16 vertex attributes, 15 varying rows with each tier's largest light set; no new draws; no work per frame. A tier that cannot fit keeps plain cards.
- **Unchanged:** the woods' and Baked's shader text, and what goes into a bake.
- Manager: white share in five bands against High's models, close and from above; the switch from model to card on High in clear, snow, dusk and night; flicker in a slow orbit; first bake time, memory and frame time. The owner sees the pictures. Lands as piece "Snow on yard trees at every quality".

### Task 71: the street ground matches the yard's lawn at the lot edge (Codex, then manager)
Seen by the Baked build: a colour step where the lot's lawn meets the street ground. The baked light is not the cause.

- **Cause:** the street ground has a grey sheen the baked lawn does not have, a lawn colour averaged slightly too dark, no species colour or patches on High, and weaker darkening in rain.
- **Fix:** a true linear mean; on tiers with grass blades the ground carries the lawn's own species colour and patches in its vertex colours, fading to an even tone 150 ft out; no specular on the ground while the baked picture is shown; lawn weather on the ground.
- **Limits:** no new draws, samplers or varyings; one uniform; no work per frame; nothing in a bake changes.
- Manager: seam colours inside and outside on Baked, High and Low in clear, rain and snow, close and from above, and a street rebuild during snow. Lands as piece "Lawn and street ground match".

## Edit in the editor (task 39 in detail, 2026-12-30)

Approved in the design, revision 6 "Hand path". Tasks 39, 72, 73 and 74 build it and land together as piece "Edit in the editor". The volume path is removed afterwards (task 40), so the clean-up cannot hold up the feature.

### Decisions
- **A separate workspace.** A street house opens in the ordinary editor page on its own stored house, with its own undo history. The household's draft, published house, bakes, sources, place and saved houses are never read into it or written by it. Loading it through **Houses** was rejected: it would replace the household draft.
- **One copy per plan.** Saving keeps a household copy of that one plan (for example `cape_cod_a`), under the same id. It replaces the built-in plan wherever the street would have used it. The built-in file is never changed, and **Use the original** removes the copy.
- **Lots keep varying.** Wall, trim, door and roof colours still differ from lot to lot, unless a person changed that finish in the editor. A changed finish is used as it is on every house with that plan.
- **Only the house.** Garden, furniture, lights, devices and extra buildings are left out of the copy, and the save says so when there were any.
- **Far and Low houses need a light file.** The browser makes it during the save with the same builder the shipped files use (11 to 32 s in Node on the dev PC). The copy is stored only when the plan and its light file are both ready.

### Workspace address
The page is `<base>/house/street/<plan id>/house/editor`. An outermost ASGI middleware takes `/house/street/<id>` off the path, keeps it in a context variable for that request and passes the rest on. Every relative address in the page then stays in the workspace with no change at any fetch site, behind Home Assistant ingress too. The auth table keeps matching the ordinary route templates.

### Task 39: the workspace on the server (Codex)
- New `services/twin_street_houses.py`: the context variable, opening, resuming and resetting a workspace, and the store for copies. New pure ASGI middleware in `services/twin_street_scope.py`, added last in `main.py` so it runs first. HTTP only; a WebSocket under the prefix is refused.
- `twin_store.py`: `_state`, `_save` and the round files use the workspace's own state and folder (`<DATA_DIR>/street_houses/<id>/work/`) while the variable is set. The read cache keys include the workspace. Materials, imports, plants and the Library stay shared. A workspace write never calls the household's change listeners.
- `twin_history.py`: a workspace session writes no automatic house save.
- **Writes are an allowlist** in a workspace: `editor/op`, `editor/edit`, `editor/session`, `twin/revert`, and the Library's own material, model, plant and import routes. Every other non-GET request, and the household-only reads (sources, sheets, builds, saved houses), returns 409 "This is not available while editing a street house."
- Routes, parents only: `GET /api/house/street-houses` (plans with `id`, `edited`, `rev`, `working`), `POST /api/house/street-houses/{id}/open` with `{"from": "work" | "copy" | "original"}`, `PUT /api/house/street-houses/{id}`, `DELETE /api/house/street-houses/{id}`.
- Reads, with the same audience as the neighbourhood map, wall panels included: `GET /api/house/twin/street-houses` returns `{copies: [{id, rev, template}]}`; `GET /api/house/twin/street-houses/{id}/{rev}.bin` returns the light file, immutable.
- `PUT` takes `{round, template, light, thumbnail}`. It checks the id, that `round` is still the workspace's current one, size limits (2 MB plan, 1 MB light file), that `twin_plan.normalize` accepts the plan with exactly one building, and the light file's header. The source record is always taken from the built-in plan, never from the request. Files are written first and the pointer last; the previous copy is kept until the pointer has moved.
- The neighbourhood revision includes the copies, so open views refresh by themselves.
- **Undo bug on the street**, found in review 5b0288: undoing an edit while the street still builds leaves the street at the edit's size (`view.js` `setStage`, which returns early without stopping the running build; 800 ft instead of 900 ft, reported settled). Fix with a test that fails first.
- Tests: `tests/test_twin_street_houses.py` (household rows, rounds, pointers and listeners byte-identical after a full workspace session with edits, undo and a refused write; two workspaces apart; two requests at once in different workspaces; every non-GET house route is either on the allowlist or refused, read from the app's route list so a new route is refused by default; ingress prefix; a viewer refused; a stale round refused; a failed write keeps the old copy), and the view test for the undo bug.

### Task 72: the editor page for a street house (Codex)
- `house_editor.html` and `editor.js` get the workspace from the page (`data-street-house`). The title names the plan. **Save to the street** and **Back to the street** replace the publish chip. Hidden: Houses, Your place, Upload more, Art director, Advanced, Start over, the build steps, Argyle, House preview. The bake queue, look queue, published check and neighbourhood view do not start.
- Every drawing, roof, opening, porch, material, Library and undo tool stays.
- No session, visibility or other browser storage key is shared with the household's editor.
- Opening an unsaved workspace again resumes it. **Start again from the original** asks first, through the app's own dialog.
- Tests: `tests/test_twin_editor_street_js.py`, plus the editor tests that cover the start-up.

### Task 73: saving, and the street using the copy (Codex)
- New `static/twin/neighbourhood/template_edit.js`, pure: `templateFromEdit(builtIn, opened, edited)` returns `{template, notes}`. It keeps the one building, moves its footprint centre to 0,0, and works out footprint, frontage, depth and class again.
  - **Stretch zones:** the authored zones stay where they are still clear of openings, dormers, chimneys, porch posts and steps; otherwise the widest clear gaps are used. The limit is lowered to what the zones can take. An axis that can take less than 5% is fixed. Both axes may be fixed: the template contract changes from one fixed axis to one or two, in JS and Python.
  - **Finishes that keep their colour:** the built-in's list is followed by record id, not by list position, and finishes a person changed are added.
  - A plan identical to the opened one gives the built-in template back unchanged. This is tested on every shipped plan.
- The light house builder moves to `static/twin/neighbourhood/light_builder.js`; the tool imports it and the shipped files stay byte-identical. It gives the page a turn between steps and can be cancelled.
- `kits.js` puts the copies over the built-in plans. A copy that does not validate is skipped with a problem listed, and the built-in is used. `light.js`, the view's light cache, `styleKey` and the type key all include the copy's revision, so an old file or bake is never used for a new copy.
- Tests: `tests/test_twin_neighbourhood_template_edit_js.py`; additions to templates, light, light files, types, low houses and view.

### Task 74: choosing a house, looks and landing (Codex, then manager)
- Neighbourhood settings get **House plans**: choose a style, see its plans with a picture, size and "Edited by you", then **Edit in the editor**, or **Use the original** on an edited one. The wall panel shows none of it.
- Manager: 42 plan pictures from the shipped plans (128x96, as the style pictures), and a picture of the copy taken at save.
- Manager checks in Chrome on demo data, High and Low: open a plan, move a wall, add a window and a dormer, change a colour, undo, save; the street shows it near and far, stretched and mirrored; use the original; the household draft unchanged throughout. Save time and longest page stall measured.
- Version, capabilities, review, `land --piece "Edit in the editor"`.

### Task 40 now also removes the volume path
`specPlan`, the compositions and the `neighbourhoodType.volume` gates go once task 74 has landed. Lots too small for any plan at 80% show the plain shell, as revision 9 says. Hand-made houses stay byte-identical. It lands with the next piece the owner can use.

## House colours (revision 10, approved 2026-12-30): tasks 75 to 79

Lands as one piece, "House colours", before "Edit in the editor". Order: 75, 76, 77, 78, 79.

### Shared contract (manager, done first)
`static/twin/neighbourhood/colours.js` and `tests/test_twin_neighbourhood_colours_js.py`. Pure: `PARTS`, `MATERIAL_PARTS`, `MATERIAL_CHOICES`, `tintable`, `cleanPicks`, `meshAreaFt2`, `houseParts(rows) -> {parts, main, partOf}`, `pickedFinish(slot, house, picks) -> {id, colour}`.

- Parts are measured on the plan's **light file in its authored size**, on every quality level, so High and Low offer the same card.
- **Second wall colour** is the largest other wall finish that takes a colour. A brick chimney is never one. Further finishes keep their own colour.
- Paint on walls, porches and gables counts as trim. Finishes under 10 square feet join the main one.
- A surface that shares a part's automatic colour follows its pick: porch ceilings follow the walls, a plain garage door follows the trim until it has its own pick.
- Not offered: glass, floors, slabs, steps, foundations, door hardware, a third fixed wall finish.
- **Payload.** The neighbourhood answer gains `house_colours: {stamp, houses: {<house id>: {colours, materials}}}`. It is never part of the map's `stamp`.

### Task 75: records on the server (Codex)
- New `services/twin_neighbourhood_colours.py`; file `house_neighbourhood_colours.json` beside the others, with the same home key. A record: `{rid, id, at_m: [x, y], area_m2, colours, materials}`.
- `compile_neighbourhood` also works out each house's centre and area in the map's own metres, from the footprint before clipping and before bearing and shift. Kept with the compiled result, never sent.
- Matching, one record to one house: exact id first (never for `estimate-` or `unknown-` ids); then position, nearest pair first, within 10 ft and 30% of the area. Unmatched records are kept.
- `PUT /api/house/twin/neighbourhood/colours`, parents only, `{house, colours, materials}`: replaces that house's picks, and moves the record to the house's present id and place. Both empty removes it. Unknown house 409, bad value 422. Returns `{house_colours}`.
- `revision()` includes the file's stamp. A house's picks do not enter the compile key.

### Task 76: colours drawn on every quality, without a rebuild (Codex)
- One resolver for the four renderers. Medium and up: `batch.js` paints instance colours from `pickedFinish`; the exact colour divided by the material's reference, no jitter, no limit. Low and Baked: `low_houses.js` keeps each house part's vertex range and writes that range only. Plain shells: walls, roof and trim from the picks; one house's colours are recomputed and copied into its own range.
- `view.js`: the picks have their own stamp. A fetch that changes only colours repaints the changed houses and keeps every mesh, tree, bird and material. The handle gains `setHousePicks(id, picks)` for instant changes from the card, and `housePicks(id)`.
- An untouched street stays byte-identical in colours, draws and programs.

### Task 77: materials (Codex)
- Light houses: the picked id chooses the batch; the authored colour rules do not move with it. Near, fully baked houses: the plan's main wall or roof finish is replaced before the bake and tagged `part`, so a lap wall that becomes board and batten gets real battens, and no old battens stay behind.
- Low and Baked: a material only changes the flat colour, so it is a repaint.
- A material change on a finished street swaps that one house: its old instances stay visible until the new ones are ready. If it needs a new draw and the street is at its limit, an automatic finish is folded by a normal rebuild instead. `materialAliases` and `settle` never fold a finish that a person picked.
- Limits: 30 draws, 350k house triangles, 3 ms steps, as today.

### Task 78: tapping a house and the card (Codex)
- `twin_view.js`: a tap that hits none of the household's own things looks for a street house. Nearest of house and ground wins. Batches, Low meshes and plain shells all answer with the house id. Never on a drag, in the editor, in walk mode, on the wall panel or kiosk, or for anyone but a parent.
- `static/twin/neighbourhood/house_card.js`: outline and card as the design says; follows `docs/ui_design_guide.md`. Shows at once, saves after 600 ms and when it closes. Undo steps back within the card. Back to automatic clears the house. A failed save says so and keeps the change on screen with **Try again**.
- A second open view changes by itself. While the card has unsaved changes, a fetch does not overwrite them.

### Task 79: looks, review, landing (manager)
- Chrome, demo data, High, Low and Baked: every part on at least ten plans, dark and light picks, brick to siding and back, reload, a second view, phone width. Colour on screen against the pick in flat light. Repaint time, material swap time, longest step, draws before and after.
- Version, capabilities, review, `land --piece "House colours"`.
