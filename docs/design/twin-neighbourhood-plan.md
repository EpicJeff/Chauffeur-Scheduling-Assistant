# The neighbourhood: plan

Design: `docs/design/twin-neighbourhood.md` (approved 2026-12-11). Contract: `chauffeur/static/twin/neighbourhood/contract.js` + `chauffeur/tests/test_twin_neighbourhood_contract_js.py` (committed first; every job builds against it).

## Shared facts

- **Frame.** Mapbox decode gives east / south metres about the geocode (`house_map._fetch`, `y_coord_down`). The plan is feet, the street along x and the lot toward +y; three's z = -plan y. With the twin's front bearing F (`twin_site.site()['front_bearing_deg']`, the map's or the dial override) and a map vector (e, n) in metres (n = -south): plan x = (-e cos F + n sin F) x 3.28084, plan y = -(n cos F + e sin F) x 3.28084. This is the same rotation as `sky/look.js` `modelDirection`. A test proves that a feature due north lands where the sun at azimuth 0 points.
- **Anchor.** The centroid of the smallest map footprint covering the geocode (the one `street_bearing` picks) maps to the centroid of the plan's main building footprint, which is its first level outline turned by the building rotation and position. With no such footprint, the geocode maps to the lot centroid. Then **Shift surroundings** (plan feet) is added.
- **Kept files** beside the database: `house_neighbourhood_raw.json` (decoded tile features in geocode-local metres, plus the DEM grid in metres, the key hash and `fetched_at`; no address, token or lat/lon) and `house_neighbourhood_state.json` (shift, last error). Placement is recomputed from raw on each GET and cached in memory by (raw stamp, bearing, plan footprint and lot fingerprint, shift).
- **Elevation.** `mapbox.mapbox-terrain-dem-v1`, `https://api.mapbox.com/v4/mapbox.mapbox-terrain-dem-v1/{z}/{x}/{y}.pngraw`, z14, 512 px tiles where available. Height (m) = -10000 + (R x 65536 + G x 256 + B) x 0.1. Tiles cover a 1150 ft radius, which is 1 to 4 requests, each through `maps.check_usage_limits_and_spikes('vector_tiles', 1)`. The kept grid is resampled into plan feet at 12 ft steps out to `radius_ft` = 1100. Datum 0 = DEM at the anchor point.
- **Off-lot height** = `blendedHeight` (contract) over the yard rectangle = lot bounding box + 50 ft (`twin_yard.js` terrain `reach`).
- **Budget (high, 450 ft).** Under 40 draws, 150k triangles, 8 new programs and 2 ms. No new uniforms or samplers in existing lit programs.

## Tasks

| # | Task | Maker |
|---|---|---|
| 1 | Contract: placed-neighbourhood schema, height decode, blend rule | Claude (done) |
| 2 | Server: DEM fetch, kept raw copy, metric compile + placement, routes, refresh, shift, revision | Codex |
| 3 | Geometry builders: terrain with blend and cover, roads, house shells, wood tree-card placement | Codex |
| 4 | Twin rendering: mount, materials and environment binding, skirt swap, tree cards, tiers, drawer UI | Gemini |
| 5 | Piece 1: browser look, cost table, review, capabilities, version, land | Claude |
| 6 | Near woods as preset trees with seasons, wind, snow | Gemini |
| 7 | Planting along neighbour fronts; birds that leave in rain | Gemini |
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
