# The neighbourhood

Slice 5 of `docs/superpowers/specs/2026-11-18-twin-environment-design.md`, which the owner approved. This document settles how it is built. Owner ruling 2026-12-11: the surroundings follow the real elevation.

**Revision 2 (2026-12-11), owner rulings on the first look.** Box-and-stripe shells read as impostors and defeat the point. Neighbours must look like they belong in the same neighbourhood as the twin, for any house, not just this one. So the style is read from each household's own twin by a vision analysis, and the neighbours are generated from that style. They have lower detail and limited landscaping, and the performance cost is kept to a minimum. This replaces the earlier house shells, their window stripe shader and the planting part of piece 2. Terrain, streets and woods are unchanged.

## What the owner gets

The twin shows the real streets, neighbouring houses, ground cover and woods around the lot, out to the stage radius, standing on the real lie of the land and fading into the existing haze. The map is fetched once and kept. It is fetched again only when the home address changes or someone presses **Refresh map**.

## Data: one fetch, kept

- **Source.** The existing Mapbox lookup in `services/house_map.py` (`_fetch`): Streets v8 roads, z16 building footprints (with `height` / `min_height` where Mapbox has them), house-number points, land use and water, and Terrain v2 land cover. Added: **Terrain-DEM v1** elevation tiles (`mapbox.mapbox-terrain-dem-v1`, raw PNG, z14 or z15). These cover the 1000 ft maximum stage radius plus margin, which is 1 to 4 extra requests through the same allowance check (`maps.check_usage_limits_and_spikes`).
- **The kept copy.** This is a new file `house_neighbourhood.json` beside the database. It holds the compiled geometry in local feet only: no address, coordinates or token. It has no expiry. The key is a hash of home, map key and compile version, so a new address triggers a new fetch. A compile-version bump recompiles from the kept raw tiles and does not fetch again, because the raw decoded features are kept beside it in `house_neighbourhood_raw.json`. The legacy 12 h cache and `/api/house/neighborhood` stay as they are for the legacy page.
- **Routes.** `GET /api/house/twin/neighbourhood` returns the kept copy, or `{status}` while a fetch runs or when none exists. `POST /api/house/twin/neighbourhood/refresh` starts one background fetch (it is refused while one is running). Changes reach open twins through the existing change notice. No new stream is added.
- **Degrades gracefully.** With no map key, no geocode or a failed fetch, the twin shows today's stage. The viewer drawer says why. Partial data, such as missing elevation or missing land cover, draws what is there, and the drawer names what is missing.

## Compile: true positions, in feet

A new metric compile, `services/twin_neighbourhood.py`. The legacy `compile_layout` scales streets and invents yards, so it is not reused.

- **Frame.** The plan's frame: feet, three's z = -plan y. North comes from `twin_site.site()` (the map bearing, or the dial override), so the streets, sun and shadows agree.
- **Alignment to the drawn lot.** Translation: the centroid of the map footprint containing the geocode is matched to the centroid of the plan's main building footprint. With no home footprint, the geocode is matched to the lot centroid. A **Shift surroundings** control (two distances in feet, viewer drawer) corrects what is left. It is kept with the neighbourhood file, not in the `house_twin` row.
- **Inside the lot is the owner's.** Map buildings inside the drawn lot are dropped, roads are clipped at the lot line, and land cover is cut out of the lot.
- **Style read (vision).** The twin's style comes from a vision analysis of the twin itself, so it works for any house:
  - **Inputs.** The client captures the twin, house only, without the neighbourhood, through the existing `view.capture` (front, rear and two corner views at 1280 x 800). The household's own house photos are added when there are any. The plan's numbers go in as text: plate heights, roof pitches, overhangs, footprint area and storeys, plus the kit's wall and roof material list.
  - **Call.** One call through the `twin` model pool (`model_pools.call_pool_json`, strict JSON, metered by `twin_cost` as `neighbourhood-style`), the same path the art director uses.
  - **Answer: a fixed style profile.**
    - The style name, for example ranch, colonial, craftsman, cape cod or split-level.
    - The storey mix.
    - Roof forms with weights (gable, hip, cross gable), a pitch range and the eave depth.
    - Wall cladding families with weights, each mapped to a material in the kit.
    - Wall colours (3 to 5), the trim colour and roof colours (2 or 3).
    - The window proportion and spacing.
    - The garage style: front, side or none.
    - Front stoop or porch frequency.
    - Landscaping density: foundation shrubs and front trees.
  - **Validation.** Every field is validated and clamped. Material ids must exist in the kit.
  - **Without a model.** With no model, no budget or a failed call, the profile is built from the plan alone (the main roof's pitch and overhang, the house's wall and roof materials and their library neighbours). The neighbourhood never waits on the call.
  - **When it runs.** It runs when a neighbourhood is first built and when someone presses **Re-read style** in the viewer drawer. It never re-runs on its own when the house is edited. The profile is kept with the neighbourhood files. A new profile recompiles the houses without fetching the map again.
- **Houses from the profile.** Each map footprint is compiled server-side into a compact neighbour record:
  - **Outline, position and ground.** The real outline, simplified under 0.5 ft and squared, at its real position and ground.
  - **Storeys.** From the map's `height` where it has one, otherwise drawn from the profile's storey mix, weighted by floor area. Plate heights come from the plan.
  - **Roof.** Sections from the twin's own block split and roof derivation (`services/twin_blocks.py`, `services/twin_roof_derive.py`), with the form seeded from the profile weights and the pitch and overhang from the profile. Tall map blocks (over 30 ft) get flat roofs with a parapet.
  - **Front.** The wall nearest a street, with a door, windows at the profile's spacing, a garage door per the garage style where a street-facing block is 20 to 26 ft wide, and sometimes a front stoop.
  - **Finishes.** Cladding, wall tint, roof material and tint, seeded per house from the profile.
  - **Landscaping.** A few foundation shrub points along the front, and 0 to 2 front trees, per the profile's density.
  - **Guesses.** House-number points with no footprint get a profile-sized rectangle facing the street.
  - **Seeding.** Every choice is seeded by the map feature and the profile, so a house looks the same every visit.
  - **What is real and what is borrowed.** The outline, position, ground and (where mapped) height are real. The style, colours and openings are inferred from the twin, because the map has no data for them.
  - **Scenery only.** These records live only in the kept neighbourhood files. They are never written into the household's house and never listed in the editor.
- **Streets.** Centre lines with a width per Mapbox class (residential 26 ft, tertiary 30 ft, primary 40 ft). Junctions are unioned into one polygon. Curbs and sidewalks are out of scope.
- **Ground and elevation.** The DEM is resampled to a 6 ft grid out to the data radius. Heights are relative to the DEM at the home footprint, so the house's ground stays at datum 0. The yard already samples its own ground (`groundAt`, including authored pads and their blend bands) over the lot's bounding box plus 50 ft. Outside that rectangle, a 30 ft band blends from the yard's edge height to the real elevation, so the lot and its pads never move (`blendedHeight` in `static/twin/neighbourhood/contract.js`). Roads inside the rectangle drape on the yard's ground. Houses sit at the lowest DEM point under their footprint, with a short plinth. Streets drape on the DEM.
- **Land cover.** Grass, park, scrub, crop, wood and water polygons in feet. These colour the ground and place woods.

## Rendering

This is a new module `static/twin/neighbourhood/`, mounted with the stage in the viewer, the wall panel and the editor.

- **Batched geometry.** The cost is a handful of draws, not one per house:
  - terrain: one mesh, with land cover baked into vertex colour and a detail-noise variation
  - streets: one mesh
  - houses: one mesh per material across all houses (below)
  - shrubs: one instanced draw; front trees join the woods' tree cards
  - woods: tree cards, instanced, one draw per tier
- **Low-detail neighbour houses.** These come from a dedicated builder (`static/twin/neighbourhood/houses.js`), not the full house generator, so the cost stays fixed and small:
  - **Walls.** The real outline extruded per storey, with a plinth down to the lowest ground.
  - **Roofs.** Built from the record's sections with the twin's own roof plane maths (`twin_roof.js` `planes`, `sectionHeight`). They have real overhangs and a fascia band, so the eaves read.
  - **Openings.** Windows, doors and garage doors are thin inset quads with a trim border: about 10 triangles each, with no holes cut in the walls.
  - **Triangle count.** About 300 to 700 triangles per house.
  - **Materials.** The twin's own library materials for cladding and roofing, so the houses read like the twin and take the twin's haze, wet, snow and sun response. A vertex-colour variant gives the per-house tint, and there is one material each for trim, glass and doors. At most 3 cladding and 2 roofing materials.
  - **Merging.** Everything is merged per material across all houses, about 8 to 10 draws in total, whatever the house count.
  - **Shadows.** The houses receive the sun shadow map where its frame reaches them and do not cast into it.
  - **Low tier (Pi).** No trim borders or stoops, and openings only on street-facing walls.
- **Own shaders for terrain, streets and woods.** The lit programs are full: 224/224 fragment vectors and 16/16 samplers on the heaviest. So terrain, streets and woods use their own small programs. They take the sun and sky light, the existing haze (`stage_haze.js`), cloud shadow and the weather surface vec4 (wet darkening, snow on upward faces), and seasons for the tree cards. Terrain, streets and woods do not use the 4096 sun shadow map, which stays framed on the house.
- **Haze and edge.** With a neighbourhood, the stage radius defaults to 450 ft (the existing setting, range 30 to 1000 ft, still overrides it). Geometry past the radius is not drawn, and the haze hides the edge.
- **Lawn.** Off-lot ground takes the lawn tint today: the yard's sampled rectangle, then a flat `distantGround` skirt disc out to 1.4 x the stage radius. With the neighbourhood, the skirt is not built and the neighbourhood terrain starts at the rectangle's edge, coloured by land cover. The rectangle keeps the lawn. The camera-centred grass blades stay inside their current reach.
- **Budget (high tier, 450 ft).** Under 25 draw calls and 120k triangles for the whole neighbourhood, with the houses under 12 draws and 60k triangles. Under 8 new programs, no new texture units in lit programs, and under 1.5 ms frame cost on the owner's desktop at 1080p. The house build takes under 4 ms per frame slice, never during a gesture. Low tier (Pi): under 15 draws and 50k triangles. The style read costs one metered model call per build or re-read. Every number is measured and reported at the gate.

## Pieces

1. **Streets, houses and land.** The one-time fetch with elevation, the kept copy, the metric compile and alignment, Shift surroundings, the drawer status with **Refresh map**, the terrain with land cover, streets, the style read with **Re-read style**, low-detail neighbour houses in the twin's style with limited landscaping, and woods as a canopy of cheap tree cards. *Once it lands, the owner sees the real street with neighbours that look like they belong with the house, on the real slope of the land, and can refresh, re-read or nudge it.*
2. **Real woods and birds.** Near woods become instanced tree models from the existing preset trees, with seasons, wind sway and snow on them, and cards stay in the distance. A few birds circle and perch, and leave when rain starts. *Once it lands, the view out back reads as real woods through the seasons.*

## Tests and checks

- Python tests for the style read with a fake model: the profile is validated and clamped, unknown materials are rejected, the plan-only fallback works, the call is metered, and there is no re-run on house edits. Compile tests on fixed synthetic tiles: alignment, lot clipping, neighbour records (storeys, roof sections from the block split, front wall, openings, seeded finishes, landscaping points), the DEM datum and lot-edge blend, refresh refused while running, no address or token in the kept file, and graceful fallbacks.
- Node tests for the geometry builders, the house builder's triangles per house, and draw and program counts.
- A Chromium live check on the demo house with a synthetic neighbourhood fixture: the default overview, the building focus, an eye-level view at the street, the house seen from across the street beside its neighbours, a night view, rain and snow. The style read is checked on two demo houses of different styles, so their neighbourhoods visibly differ. Pictures use demo data only.
- Cost table: draws, triangles, programs, compile time and frame time, high and low.

## Out of scope

Editing neighbour houses, reading each neighbour's real siding or colour, sidewalks and curbs, cars, street lights, and anything that could read as a device's state (smoke; neighbour window glow is seeded at random and follows only the clock).

## Revision 3 (owner, 2026-12-11): the twin's own houses, decimated and reused

Supersedes the "Low-detail neighbour houses" bullet, the shrub and front-tree bullet, and the budget bullet above. Everything else stands.

**Why.** One style repeated over plain shells looks thin, and stand-in plants do not belong. The owner asked for full-detail houses, decimated as model import does.

**Spike (2026-12-11, demo cottage, high).** `buildTwin` exterior without the yard: 10,749 triangles in 27 materials. The model-import path (`model_lods.simplifyGeometry`, error 0.01) leaves it unchanged, because every material piece is under its 1,000-triangle floor. Welding positions and running meshopt `simplify` directly gives 4,980 (ratio .5, error .02), 2,419 (.25/.05), 878 (.1/.1) and 443 (.05/.2), in 24 to 44 ms per house. The visual quality of each level is still to be seen (task 12 gate).

**House types** (`static/twin/neighbourhood/types.js`, pure).
- Cluster the compiled records by outline class (rectangle or L), area bin, storeys, roof form and garage. Make at most 16 types per profile (8 on low). Each type is the cluster's median record, varied by the profile: porch or stoop, window rhythm, cladding (up to 3 library materials) and roof material.
- Each type becomes a one-building twin plan in the house's local frame: outline, levels (`plate_ft`), roof sections (from the record), openings, and a porch, stoop or garage door. The same plan schema the twin uses, so `buildTwin` needs no special case.
- Fit: for each record, pick the type with the least outline error after rotating to its `front` and scaling (each axis within 10%); mirror when it fits better. The nearest 12 records (high; 0 on low) get their own type from their own outline.
- Palette: per-house wall, trim and roof colours from the profile palette with jitter. Next-door houses (within 40 ft) never get the same type and palette.

**Bake** (`static/twin/neighbourhood/bake.js`).
- `buildTwin(typePlan, kit, tier, {viewing: true})`. Keep exterior meshes only: drop rooms, floors, ceilings, interior walls, furniture, lights, effects and the yard. Drop parts whose largest extent is under 0.3 m.
- Collapse materials by role into slots `cladding`, `roof`, `trim`, `glass`, `door`, `garage`, `foundation`, `porch` (low: `walls`, `roof`, `trim`, `glass`).
- Per slot: weld, then meshopt simplify with attributes (normal, uv), into LOD A (.5/.02) and LOD B (.1/.1); the nearest-12 types are kept at LOD A only. Done in the existing LOD worker where available, otherwise idle-sliced.
- `buildTwin` is synchronous. Task 12 measures it per type. If one type costs over 4 ms on the main thread, types are built one per idle frame with a hitch report, moved to a worker, or cached in IndexedDB keyed by the profile stamp, kit version and type key (the cheapest that meets 4 ms).

**Draw** (`view.js`).
- One `THREE.BatchedMesh` per slot holding every type's LOD geometries. Each instance takes a matrix (position, front rotation, fit scale, mirror) and a colour (the per-house palette). Glass has a second batched mesh for lit windows at night, with emissive bound to the existing `setNightGlow`.
- LOD by distance from the stage centre, at build time: under 150 ft LOD A, 150 to 300 ft LOD B, beyond 300 ft the existing `houses.js` simple shells (low: LOD B under 150 ft, shells beyond).
- Texture units: a batched mesh adds its matrix and colour data textures (2 units) to the library material's maps. Counted against the 16-unit limit and reported.

**Plants** (`static/twin/neighbourhood/plants.js`).
- Front trees: 3 variants from the twin's preset trees (`twin_yard.presetTree`), chosen by the profile and season, generated once, trunk decimated, leaf count reduced, instanced (2 draws per variant). Shrubs: 2 variants from the yard's shrub species, or a preset shrub, instanced.
- Low: 1 tree and 1 shrub variant. The woods keep their cards until piece 2, which reuses these variants.

**Budget** (replaces the budget above; dense test, 465 houses, 450 ft).
- High: whole neighbourhood under 30 draws, 450k triangles, 2 ms per frame on the owner's desktop at 1080p. Houses under 350k triangles.
- Build: at most 4 ms per frame slice, never during a gesture. The first-view total is reported.
- Low (Pi): under 15 draws and 80k triangles.
- No new texture uploads beyond the plant variants' bark and leaf maps (shared with the yard where the same preset is used).

**Checks.**
- Task 12 gate: one type at source, LOD A and LOD B, side by side, posted to the owner before tasks 13 to 15 start.
- Node tests: clustering and fit, no shared type and palette next door, deterministic types, slot collapse, LOD triangle ceilings, batched draw count, budgets on the dense fixture.
- Chromium: both demo styles; overview, street eye, close neighbour, across the street, night, snow; high and low. Plus the cost table.

## Revision 4 (owner, 2026-12-12): houses from references

Supersedes how house *styles* are chosen in revisions 2 and 3: the profile, the six fixed archetypes and the plan-only fallback. The data, compile, terrain, streets, the type/bake/batch pipeline (revision 3) and the budgets stand.

**Why.** Houses generated from no reference have too little variety and no character. The root cause is vocabulary, not only reference. The generator has 6 massing shapes, roof kinds gable/hip/shed/flat, and one roof material (standing-seam geometry). The library has no shingle and no lap siding. So every reference path below needs a richer kit too. The owner also wants to build their actual neighbourhood from their own photos, recognisably.

### One spec: the style kit

Every reference becomes the same validated JSON, a **style kit**. The generator builds only from kits.
- **Massing parts.** A main block plus up to 3 parts, each with a role (wing, garage, ell, projection, porch, bay, dormer), a size and place relative to the footprint, storeys, and a half storey.
- **Roof per part.** Form: gable, hip, shed, flat, and added gambrel and saltbox. Ridge direction relative to the street, a pitch range and the eave depth.
- **Cladding per facade and storey.** Examples: brick lower front with lap siding above; stucco all round. Each is mapped to a library material.
- **Openings per facade.** Window size, proportion and rhythm, grids, shutters, door style and place, garage door count, width and style.
- **Features.** Chimney (place and material), front porch kind and depth, stoop.
- **Palette.** 3 to 5 wall colours, trim, door and roof colours, with jitter ranges.
- **Weights and ranges.** So one kit yields many distinct houses, seeded per lot.

### Three ways to get a kit

1. **Built-in style library (ships).** About 24 kits covering North American houses from the 1900s to today:
   - ranch and raised ranch;
   - split-level;
   - Cape Cod;
   - colonial and Dutch colonial (gambrel);
   - saltbox;
   - craftsman and bungalow;
   - foursquare;
   - Tudor revival;
   - minimal traditional;
   - mid-century;
   - contemporary farmhouse;
   - 1990s and 2000s suburban (front garage), and others.

   They are authored once, offline and by hand with vision help, from public-domain or CC0 reference photos. Only the kits and their sources ship; the photos do not. The library page in the drawer shows each kit as our own render.
2. **The twin's style read (changed).** The existing vision call now returns **kit weights**: which library kits fit this house's neighbourhood and how much, plus palette hints. It no longer returns a free profile. The drawer shows the mix (for example "Ranch 50%, Split-level 30%, Minimal traditional 20%"), and a person can change it by hand. With no model, the mix comes from the plan's roof form, storeys and footprint area.
3. **Your own photos (new).**
   - **Street style.** Add a photo of any house typical of the area. Vision turns it into a new kit, which joins the mix.
   - **This house.** In the viewer, pick a neighbour house and attach 1 to 3 photos of it. Vision reads a **per-house kit**. The map gives the footprint and position, the photo gives everything else: massing parts and where they sit on the footprint, roof forms and pitches, cladding, colours, openings per facade, porch, garage and chimney. That house is then built from its own kit, at full twin detail at any distance. At most 40 photo houses, counted in the budget.
   - **Similarity check.** After a photo house is built, it is rendered from the camera estimated from the photo. One vision call compares the photo and the render, and returns corrections to the kit (at most 2 rounds) and a score. The drawer shows the photo beside the render. The gate test is blind matching: shown a render and 4 photos, the model must pick the right photo at least 80% of the time on the test set.
   - **Hand path.** Every kit and every photo house has an edit card in the drawer: style, storeys, each part's roof form and pitch, cladding, colours, garage and porch. The photo only fills it in, so a person can always correct what the read got wrong, and Re-read never overwrites a hand edit without asking.
   - **Privacy.** Photos stay in the household's data folder. They go only to the same vision model pool the twin's photo path already uses, metered as `neighbourhood-style`. Never into the repo, notes or pictures shown. Tests use invented or public-domain images.

### Generator vocabulary (needed by all three)

The owner rule *generated equals hand-made* applies. Every addition is an ordinary twin editor piece, usable on the owner's own house, with add, select, edit and delete. None is neighbour-only.
- **Roof kinds:** gambrel and saltbox.
- **Chimney:** a roof-penetrating box with cap, placed on a roof plane or an outside wall.
- **Cladding per wall face and storey:** walls already carry an outside material, so the gap is a split height, for example brick to the sill line.
- **Shutters:** a per-window option.
- **Materials:** asphalt shingle, clay tile and lap siding from Poly Haven CC0, colour-map driven as the owner ruled for flat surfaces. Standing seam and board and batten stay as they are; the parked material-drives-geometry work is not taken on here.
- Bay windows are deferred unless the library kits show they are needed for recognition.

The plan audits each one first and reuses what exists.

### Checks

- The owner's own house: neighbourhood built against the owner's real twin and judged by me. It is described in words only and never shown, because pictures use demo data only.
- A new demo house with real massing (garage wing, cross gable, porch) is added, so shown pictures are a fair test.
- Kit gallery: every library kit rendered, so the owner can judge variety.
- The photo test set gets the blind-match score above, plus side-by-sides of a public-domain photo against the generated house.
- The cost table stands as in revision 3. Photo houses are counted against the 350k house triangle budget.

### Pieces (replaces the pieces above)

0. **Streets, land and first neighbours (interim, 2026-12-12).** What is reviewed before revision 4: real terrain, streets, the twin-built near ring (archetypes) and shells beyond, with the near ring measured from the lot edge so every lot gets detailed neighbours. *Once it lands, the owner sees the real ground and streets around the twin with neighbour houses in place; piece 1 then replaces how the houses are styled.*
1. **Streets, houses and land.** Terrain, streets, the kit library, the vocabulary additions, the twin's style read as a kit mix with a hand-editable mix, and the twin-built near ring plus shells beyond. *Once it lands, the owner sees the real street with varied, characterful neighbours in styles that suit the house. The owner can change the style mix and can use the new roof kinds, chimneys, shutters and materials on their own house.*
2. **Your neighbourhood from photos.** Street-style photo kits, per-house photo kits with the similarity check, and per-house edit cards. *Once it lands, the owner can photograph the houses on the street and see each one rebuilt recognisably in the twin.*
3. **Woods, plants and birds.** Instanced preset trees and shrubs for front yards and near woods, seasons and birds (old piece 2 plus task 15).

## Revision 5 (owner, 2026-12-13): houses as volumes, styles read from photos

Adds to revision 4. The data, terrain, streets, type/bake/batch pipeline, budgets, the mix and the editor vocabulary stand.

**Why.** The owner: "every house is a rectangle". In code, `types.js` passes only the map box (width by depth) to `houseFromKit`, and `carvedParts` keeps every part inside that box: the main block keeps at least 50% of each axis, and front and back strips are at most 35% of the depth. Only a 6-point map outline reaches the ell path. So the 24 styles are boxes with bits attached. The owner also asked whether the existing photo readers could build the styles. They can: `services/house_photo_structure.py` already reads a photo into front volumes (facade span, forward or recessed, storeys, ridge across or along, porches, gables, dormers) and then details (openings, finishes, palette).

### Kit schema v2: a house is 1 to 4 volumes

`KIT_VERSION = 2`. `main` and `parts` are replaced by `volumes`, and the rest of the kit (cladding, openings, features, palette) stays as it is.
- **Volume.**
  - `role`: main, wing, garage, ell, projection or connector (a breezeway).
  - Its own `storeys`, `roof` (form, ridge, pitch, eave) and `floor_ft` (0, or about 4 for a split-level half level).
  - Its place in a **composition frame**: the front width runs 0 to 1 left to right, and depth is in feet from the street face. Fields: `x` (range of the left edge), `width` (fraction range), `setback_ft` (range; negative means it stands forward of the main face), `depth` (fraction of the lot's footprint depth) and `chance`.
- **Composition picks.** A kit lists 1 to 4 compositions, weighted. A composition is an ordered list of volumes. Examples:
  - ranch with an end garage set 2 to 6 ft forward;
  - cape with a breezeway and a garage set back;
  - split-level with a two-storey block and a one-storey wing raised 4 ft;
  - colonial with a side wing set back 4 to 10 ft;
  - foursquare as a single cube (some styles really are boxes).
- **Fit to the map, not to its box.** The map footprint is the truth for area, frontage and position. `houseFromKit(kit, outline, seed)` takes the real outline polygon:
  - **Rectilinear L, T or U outlines** (up to 12 points after simplifying at 1 ft) are cut into rectangles. The largest is the main volume, and the kit's roles, storeys and roofs are assigned to the rest by size and side.
  - **Rectangles and other shapes:** the composition is laid out and scaled so that its total area is within ±15% of the footprint and its frontage within ±10%. Volumes may leave the box by at most 8 ft or 20% of the depth, whichever is less, and never cross the lot line or another footprint. A check after placing rejects volumes that overlap one another (the task 22 S1 follow-up).
- **Old kits.** A v1 kit converts on load: the main block plus its parts become one composition. That keeps hand-made and street kits valid.
- **Hand path.** In the drawer's kit card, a composition shows as a small plan: volume rectangles with role, storeys and roof form, which can be edited, added and removed. A plan that a person edits by hand is never overwritten by a read.

### Building it: one twin building, many volumes

Each volume becomes its own roof section, at its own plate and level. The roof joins already shipped make the valleys where volumes meet. A `floor_ft` offset becomes a level elevation, and the plan task checks how levels are offset today before choosing between this and a second building. Garage doors go on the garage volume's street face, or on a side face when the composition says side entry. Porches attach to the face of the volume they name. Doors and windows are laid out per volume face. Budgets stay as in revision 3, and the type count stays at 16 High and 8 Low. A composition change counts as a new type signature.

### Photo reader into kits

`services/neighbourhood_kit_read.py` runs the existing two-stage reader, structure and then detail (`house_photo_structure.py`, same model pool, metered `neighbourhood-style`), and maps the result to kit v2:
- each front volume, from facade span, forward or recessed, storeys and ridge, becomes a volume with its x and width;
- depth comes from the map footprint, or the style's default for a street-style photo;
- details become openings, cladding and palette.

The code derives the kit; the model only observes, the same rule as `roof_observe`. Reads are recorded, so tests replay them without a model.
- **Street style (piece 4 below).** Add 1 to 3 photos of a house typical of the area. The reader returns a kit with narrow ranges around what it saw, and the kit joins the mix with an edit card.
- **Library from photos.** Each of the 24 library kits is re-read from 2 or 3 public-domain photos of that style. The sources are the Library of Congress HABS collection and Wikimedia Commons public-domain or CC0 photos, with each URL and licence recorded in the kit's `source`. The reads are merged into ranges and hand-checked in the gallery. Only the kits and their source links ship; the photos never enter the repo.

### Pieces (replaces revision 4's pieces after "24 house styles and the style mix")

4. **Houses with real shapes.**
   - Kit v2 volumes, L, T and U map outlines used, the 24 kits rewritten as compositions, the composition editor, the geometry worker and cache (task 14), looks and cost.
   - *Once it lands, the owner sees neighbours with stepped fronts, set-back garages, wings, ells and split levels that follow the map's footprints, and can edit a style's compositions.*
5. **Styles from photos.**
   - The photo reader into kits, "Add a street photo" in the drawer, and the 24 library kits re-read from public-domain photos.
   - *Once it lands, the owner can photograph a typical house on the street and get a style that joins the mix, and the built-in styles are grounded in real houses.*
6. **This house from photos.** Revision 4's per-house photo kits, the similarity check (blind match ≥ 80%) and per-house edit cards, all built on the reader from piece 5.
7. **Woods, plants and birds.** As before.

### Checks

- Every check from revision 4 still applies.
- Gallery sheets per kit show 3 seeds each, with the map outline drawn under each house.
- A shape test confirms that no volume overlaps another, every volume is attached, and area and frontage are within tolerance.
- The owner's house and the demo street are checked in the views the owner uses.
- For piece 5: side-by-sides of a public-domain photo against its read kit, and a test that replays recorded reads.

## Revision 6 (owner, 2026-12-13): every style is a set of real house plans

Supersedes revision 5's kit schema v2 (volume compositions), "Building it" and the composition editor. The data, terrain, streets, the type/bake/batch pipeline (revision 3), budgets, the mix, the editor vocabulary and the photo reader stand; the reader now writes plans (below).

**Why.** The owner, after task 28: the 24 styles still read as rectangles, there are no dormers, and the neighbourhood uses one or two of the many features the editor builds. Root cause: `types.js specPlan` is a second, smaller house generator. Every editor feature (dormers, cross gables, bump-outs, porch options, awnings, stepped walls) has to be rebuilt inside it, so most never are. Volumes made it an L at best. The owner asked on 2026-12-13 why the existing house generator is not used; this revision uses it.

### A style = its kit + 3 to 5 template plans

- **Template plan.** An ordinary `chauffeur.twin.plan/2` plan with one building, exterior only: levels, walls, openings, roof sections (dormers and cross gables through the shipped roof joins), porches with their options, chimneys, garage doors, awnings, cladding split and shutters. It is exactly what a person could draw in the editor; `buildTwin` takes it with no special case.
- **Template header.** Footprint class (rectangle, L, T, U), authored frontage and depth, the street face, **stretch lines** (where the plan may lengthen or shorten along each axis), and **optional elements** with chances (porch, dormers, shutters, chimney, awning, side entry).
- **The kit keeps** palette, cladding and roof material picks, opening styles, era and notes. Its massing fields go.
- **Footprint variety rule.** In each style at most one template may be a plain box, and only in styles that really are boxes (foursquare, modern box). Every other template has at least two front-plane offsets or a bump-out (bay box, entry projection, garage forward or back), and a jog or ell at the back. Dormer styles (Cape Cod, Dutch colonial, bungalow, craftsman, shingle cottage, Tudor, foursquare, saltbox) show dormers on most templates.
- **Files.** `static/twin/neighbourhood/kits/<style>/plans/<n>.json`, listed in the kit. Codex authors them with a small offline helper that writes standard plan records. Each is validated by `services.twin_plan.normalize`, built by `buildTwin`, passed through the bake quality gate, and judged by me in the gallery.

### Sources and eras (owner, 2026-12-13)

Approved by the owner in the chat with this addition. Every template is traced from a real house, never invented, and records its source in its header (`source: {kind, url, licence, era, note}`).
- **Era mix (owner rule).** Mostly modern: at least 60% of all templates from 1980 to today, about 25% from 1960 to 1980, and at most 15% older. The style list is rebalanced to match: the built-in mix and the 24 styles lean to what is built now (1980s to 2000s suburban, neo-traditional, transitional, builder craftsman revival, contemporary farmhouse, modern prairie, modern box). Older styles keep 1 to 2 templates each and a lower default weight.
- **Modern sources.** Builder plans are copyrighted architectural works and are never copied. Modern templates combine:
  - real footprints from OpenStreetMap building outlines in post-1980 subdivisions, traced at survey quality (ODbL, attributed);
  - elevations read from public-domain, CC0 or CC-BY street photos (Wikimedia Commons; attributed);
  - US government designs where published (for example DOE Zero Energy Ready and Solar Decathlon houses).
  - **Widened for post-2000 houses (owner, 2026-12-13).** Commons has almost no whole-front photos of 2000-2020 tract houses, and newer OSM outlines are often plain boxes. So photos may also come from Flickr (CC-BY or CC0 only) and US government case studies, and outlines from open county or regional footprint layers (licence recorded). Where no single house has both, a photo and an outline of the same plan in the same tract may be paired; the match is argued in the sources report and the template's `source.note` says "matched, not same house". Every other line of the quality bar stands. If this still falls short, the owner may supply street photos.
  - **Builder photos in government case studies are reference only (owner, 2026-12-14).** A photo a builder took and DOE published may be used to read the shape and the elevation, never shipped, committed or shown in the gallery. The template credits the builder and DOE in `source.note`.
- **Older sources.** Public-domain mail-order plan books (1908 to 1940), Library of Congress HABS measured drawings, and post-war small-house plan books.
- A style with no usable modern source is flagged to the owner, never filled in by invention.
- The gallery shows each template beside its source footprint and photo or elevation.

### Proof first and the quality bar (owner, 2026-12-13)

**One plan, end to end, before any more.** One 1990s suburban house is sourced, traced, opened in the editor as a normal house, rendered beside its photo, stretched to a smaller and a larger lot, and placed on the demo street. The owner judges it. Sourcing and tracing for the other styles start only after that.

**A source is good only if it passes every line:**
1. **Licence** allows tracing and shipping derived data (ODbL, PD, CC0, CC-BY, CC-BY-SA, US government work), and is recorded.
2. **Evidence for every part.** A footprint with real detail (garage offset, jogs, bays, porch) and a photo of a whole front showing storeys, roof form, dormers, porch, garage and window rhythm. Nothing in the template is guessed; a part with no evidence is left out.
3. **Consistent.** Footprint and photo agree on width, storeys and garage side, to within what the photo can show; dimensions are plausible for the era (frontage, depth, area, wall heights).
4. **Typical, not odd.** A common house of its style and era, not a one-off or a heavily altered one.
5. **Era** known to within a decade.
6. **Exercises the style.** It carries the features the style is known for (for example dormers for a Cape Cod, a front garage for a 2000s two-storey).

Each candidate is scored against this list in the sources report, and the manager checks the score before tracing.

**Sides the photo cannot show (owner, 2026-12-13): windows on every side.** Side and rear openings are derived by one rule (`derive_openings` in `tools/neighbourhood_template.py`): the front's own units per storey, the front's rhythm, stacked between storeys, corners 2 ft clear and roofs, porches and stretch lines 1 ft clear, at most one opening per 10 ft. The rear living area gets a 6 ft patio slider. Each exposed garage side or rear wall gets one small window, and one service door goes on a side away from the street. A gable vent is mirrored only where the front shows one. Shutters stay on the front. Every derived opening is flagged `derived: rule`, so it never counts as evidence. Line 2 above still governs everything the photo does show.

### Fit to the lot

- Pick a template by the map outline's class and aspect, rotate it to the front, and mirror it when that fits better.
- **Stretch, do not scale.** Walls move at the stretch lines, so doors, windows, dormers and porches keep their real sizes; windows along a stretched wall are re-spaced by the style's rhythm. Each axis stays within the template's own limit (at most ±25%).
- **Best fit, no growing (owner, 2026-12-14).** Each lot takes the style's plan that fits its footprint best: large plans for large lots, small plans for small ones. Ranked by how far the footprint lies outside the plan's stretch range, then by class match, then by the stretch needed. When no plan reaches the footprint, the closest one is used, stretched only to its limit and centred on the footprint; an undersized plan is preferred to an oversized one. Only a footprint more than 10% smaller per axis than every plan at its limit keeps the volume path. No added garage bays or other grown parts.
- The map footprint is the truth for area, frontage and position, not for its exact shape (map outlines are coarse). Houses never cross the lot line or another footprint.
- Per lot: template, mirror, stretch, palette, materials, optional elements and opening styles. Next-door houses never share both template and palette (existing rule). Types stay at 16 High and 8 Low.

### Hand path

The drawer's style card lists its templates. **Edit in the editor** opens one as a scratch house in the twin editor with every tool. **Save** stores a household copy of the style, which wins over the built-in; the built-in is never changed. A plan edited by hand is never overwritten by a read.

### What goes

`specPlan`, the volume compositions, the union-wall height bands and the generator's `neighbourhoodType`-gated rules from tasks 27 and 28 are removed before the piece lands, once nothing reaches them. Hand-made houses stay byte-identical throughout (existing test).

### Photo reader (piece 5)

The two-stage reader's front volumes and details map to a template plan through the same offline helper, instead of to a composition. The model only observes; the code derives the plan.

### Pieces (replaces revision 5's piece 4)

3z. **Neighbourhood switch** (owner, 2026-12-14, ships first). A **Neighbourhood** button in the viewer's mode strip (beside Sound) and in the editor's view panel turns the whole neighbourhood on or off. Off by default, remembered per device. Off means nothing is fetched or built and the yard returns to its old distant ground and stage radius; on mounts it as today. Wall panels follow the same rule. *Once it lands, the house is clear by default and anyone can turn the street on when they want it.* Hiding neighbours that block the camera comes later.
4a. **1990s suburban houses from real plans** (2026-12-14). The five traced 1990s suburban plans, best-fit picking, and looks and cost. *Once it lands, every 1990s suburban neighbour is one of five real plans, sized to its lot, built by the same generator as the owner's house; other styles keep the volume houses until their plans land.*
4. **Houses from real plans.** Template format and helper, 24 styles × 3 to 5 templates, fit and stretch, Edit in the editor, retiring the volume path, the geometry worker and cache (task 14), looks and cost. *Once it lands, the owner sees neighbours with jogs, bump-outs, set-back garages, ells, dormers, cross gables and porches, built by the same generator as their own house, and can open any style's plan in the editor and change it.*
5. Styles from photos, 6. This house from photos, 7. Woods, plants and birds: as revision 5, with the reader writing plans.

### Checks

- Gallery per style: every template at its authored size and stretched to ±25%, front three-quarter and top-down with the map outline.
- Tests: the footprint variety rule per style; dormers present on dormer styles; stretch keeps opening sizes and re-spaces windows; fit area and lot-line rules; every template normalises and passes the bake quality gate; hand-made byte parity; budgets on the dense fixture (High under 450k triangles and 30 draws, Low under 80k and 15).
- The owner's house and the demo street, in the views the owner uses.

## Revision 8 (owner, 2026-12-27): woods and plants first

Replaces piece 7 and the **Plants** section of revision 3, and moves them ahead of pieces 5 and 6 and of Edit in the editor.

**Why.** The owner: the current woods look awful, and woods and plants come before houses from photos and editing neighbours in the editor. Today every woods tree is two crossed flat quads with one 64 px canopy drawn in code: no trunk, one shape, one outline, up to 6,000 on High and 1,500 on Low. Front trees use the same card and shrubs are 18-triangle domes.

**Approach (recommended).** Reuse the yard's trees. Since v2.499.1218 the yard renders each generated tree into a picture card with depth and surface data, summer and bare images, the season's leaf colours, corrected light and leaf coverage that holds with distance. The woods draw from those same sources, so a neighbour's oak matches one in the yard.

**Piece A: Woods.**
- 6 to 8 looks: large and small broadleaf trees, conifers and two understorey plants, 2 to 3 shapes each, all in one shared texture so the far woods stay one draw.
- Far: picture cards, never closer than 120 ft to the camera's usual views. Near: real tree models along the wood's edge facing the lot, with the existing swap by size on screen. High and Max only; Medium and Low use cards throughout.
- Layout: clumps instead of an even grid. Tall crowns inside, smaller trees and brush at the edge, height and tint varied per tree, a darker leaf-litter ground under the canopy that fades into the lawn. Roads, houses, water and the lot stay clear, as now.
- Mix: from the household's own planted trees where it has some, else by latitude. A **Woods** row in the Neighbourhood settings changes the share of each look by hand.
- Seasons, wind, snow, haze and cloud shadow come from the yard's materials. No lighting changes.
- *Once it lands, the owner looks past the yard and sees believable woods in every season.*

**Piece B: Front yards.** Front trees use the same looks. Foundation shrubs become real shrub models near and cards further off, grouped along the front wall clear of doors, steps and garage doors. *Once it lands, neighbour houses sit in planted yards instead of on bare ground.*

**Piece C: Birds** (after the remaining library houses): as first designed.

**Cost.** Measured first, on the dense street and the owner's usual views. Targets over today, both pieces together: High at most 10 more draws and 250k more triangles, with frame time within 1 ms on the dev PC; Low at most 2 more draws and no real tree models. No material goes over 16 texture units. Tree pictures are made in idle time, never during a gesture. The tree counts are set by these measurements, not fixed here.

**First step, a look check.** One stand of woods, old beside new, from the yard, the street, the default overview and above, in summer, autumn, winter and snow, on High and Low. The owner sees it before the rest is built.

**Checks.** Placement (nothing on roads, houses, water or the lot; same map gives the same woods), draw and triangle budgets, both seasons' pictures present, household yard output unchanged, and Chrome captures of the views above on demo data.

**New order.** Woods, front yards, the remaining library houses (Tudor, bungalow, farmhouse, foursquare, then the rest), birds, editing neighbours in the editor, then houses from photos.

## Revision 9 (owner, 2026-12-28): every house uses a traced plan

Short version with the numbers: `twin-neighbourhood-light-houses-approval.md`. Replaces the plain shells for every lot that can take a plan, and the reducer levels of revision 3.

**Two levels.** Full street bake within 100 ft of the lot edge, at most 12, as now. Light everywhere else inside the drawn radius. No middle level: the Library reducer's 1% version kept 7,400 to 11,200 triangles and opened windows and walls.

**Light house, made offline** by a tool from two High bakes of the authored plan, with and without openings:
1. Walls, storey bands and gable fills come from the bake without openings. Roofs, foundations, trim and porches come from the full bake. Battens and standing seam ribs are dropped.
2. Coplanar triangles are joined into outlines and cut again. Walls take UVs in feet from station and height.
3. Faces no outside direction can reach are dropped (rays from sample points on each triangle).
4. Each opening becomes flat rectangles .045 m out from the nearest visible wall: glass, casing, sash bars, door, garage door with section lines, shutters. Glass keeps its window id, so lit windows still work.
5. Boxes replace small solid parts. Every third picket stays, three times as wide.

**Files.** One compact binary per template with its slots, window ids and optional record groups, plus a hash of the plan. A test fails when a plan changes and its light file does not. Loading applies `stretchPoints` to the vertices, prunes unrolled optional groups and feeds the existing batches, so materials, tints, mirroring and window glow are shared with the full houses.

**Every lot gets a plan.** Style roll as now. If no plan in that style fits, roll again among the styles in the mix that fit, then among all styles. If still none, the closest plan scaled down by at most 20%. Below that the plain shell stays. Houses never grow past their map outline by more than today's rules allow.

**Types.** The cap of 16 applies to full types only. Light types are shared by template and stretch.

**Budgets.** High 450k triangles and 30 draws for the whole neighbourhood; finishes still fold together when draws run out. Adding a type to the batches must stay under the existing step limit.

**Pieces.** 1: High and Medium. 2: Low and Baked, one vertex-coloured batch and one glass batch, after its own look check.

## Revision 10 (owner, 2026-12-30): the colours of each house on the street

Short version: `twin-neighbourhood-house-colours-approval.md`. Comes before "Edit in the editor" (revision 6, Hand path), which waits.

**Why.** The owner: a neighbour's house in its real colour does more to make the street feel like yours than an exact plan.

**What is stored.** One record per changed house, for the household: optional colours for `wall`, `wall2`, `trim`, `trim2`, `door`, `garage`, `roof`, and optional materials for `wall` and `roof`. Anything left out stays automatic. Records live in their own file beside the map files, under the same home key, so another address never gets them. Each keeps the map id and the footprint's centre and area in the map's own metres, which do not move with the bearing or the shift.

**Matching after a map refresh.** By id first. If the id is gone, the nearest unclaimed footprint within 10 ft and 30% of the area. Houses estimated from an address have no lasting id and always match by position. A record without a match is kept, not deleted.

**Which part is which.** Traced plans keep some photo colours fixed, on doors, trim, gables and whole walls, so the automatic colour roles do not cover everything a person sees. For each house and slot the surfaces are grouped by finish and measured: the largest wall group is **Walls**, the rest **Second wall colour**; the same for **Trim** and **Shutters and details**. A pick replaces the fixed colour of its group. The card lists only the parts the house has. Concrete, steps, glass and natural wood floors are not offered.

**The colour shown is the colour picked.** Picks skip the per-lot jitter and the tint limit used for automatic colours. Red, brown and buff brick keep their own colour, so choosing one hides the colour row; painted brick takes any colour.

**Drawing.** A colour change writes instance colours on Medium, High and Max, and that house's vertex colours on Low and Baked. No rebuild, no new draw, no new sampler. A material change is part of the plan for a fully baked house and moves the instance to another material batch for a light one. A picked material is never folded into a commoner one when draws run out; an automatic one is folded instead. Colours have their own stamp, apart from the map's, so an open wall panel recolours without rebuilding the street.

**The card.** Viewer only, parents only. A tap on a street house, not a drag, outlines it and opens the card. Changes show at once and save after a short pause. **Undo** steps back within the card, **Back to automatic** clears the house. Taps on the household's own house, yard and devices always win.

**Limits.** The budgets of revision 9 stand when a street is built. A material change on a finished street never rebuilds it: that house is swapped in place, and a material nobody else uses may take the street past 30 draws until the next load folds an automatic finish. More than 10% over the triangle limit, that house uses its light version. Nothing changes in lighting or in the household's bake.

**Checks.** Records survive a refresh with changed ids, a shift, a bearing change and a new style mix. Every part of every shipped plan is either on the card or in the list of parts not offered. Full, light, plain and Low houses show the same pick. Chrome on demo data, High, Low and Baked: tap, pick, reload, second open view.

**Later, not in this piece.** "Try another plan" for one house, on the same card.
