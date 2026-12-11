# The neighbourhood

Slice 5 of `docs/superpowers/specs/2026-11-18-twin-environment-design.md`, which the owner approved. This document settles how it is built. Owner ruling 2026-12-11: the surroundings follow the real elevation.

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
- **Houses.** Each footprint is simplified (under 0.5 ft) and keeps its real outline. Wall height comes from the map's `height` when it has one. Otherwise it is one storey (10 ft) under 1600 sq ft and two storeys (19 ft) above that. Roofs are 6/12: gable over near-rectangular footprints (area above 85% of the minimum rotated rectangle), hipped otherwise, and flat when the map's height says a tall commercial block. Houses estimated from house numbers (only where no footprint exists) are flagged and drawn in a paler, flatter tone so they read as guesses.
- **Streets.** Centre lines with a width per Mapbox class (residential 26 ft, tertiary 30 ft, primary 40 ft). Junctions are unioned into one polygon. Curbs and sidewalks are out of scope.
- **Ground and elevation.** The DEM is resampled to a 6 ft grid out to the data radius. Heights are relative to the DEM at the home footprint, so the house's ground stays at datum 0. The yard already samples its own ground (`groundAt`, including authored pads and their blend bands) over the lot's bounding box plus 50 ft. Outside that rectangle, a 30 ft band blends from the yard's edge height to the real elevation, so the lot and its pads never move (`blendedHeight` in `static/twin/neighbourhood/contract.js`). Roads inside the rectangle drape on the yard's ground. Houses sit at the lowest DEM point under their footprint, with a short plinth. Streets drape on the DEM.
- **Land cover.** Grass, park, scrub, crop, wood and water polygons in feet. These colour the ground and place woods.

## Rendering

This is a new module `static/twin/neighbourhood/`, mounted with the stage in the viewer, the wall panel and the editor.

- **Batched geometry.** The cost is a handful of draws, not one per house:
  - terrain: one mesh, with land cover baked into vertex colour and a detail-noise variation
  - streets: one mesh
  - walls: one mesh with per-house tone in vertex colour, plus window bands from a procedural stripe (no texture)
  - roofs: one mesh
  - woods: tree cards, instanced, one draw per tier
- **Own shaders.** The lit programs are full: 224/224 fragment vectors and 16/16 samplers on the heaviest. So the neighbourhood uses its own small programs. They take the sun and sky light, the existing haze (`stage_haze.js`), cloud shadow and the weather surface vec4 (wet darkening, snow on upward faces), and seasons for the tree cards. The neighbourhood does not cast into or receive the 4096 sun shadow map, which stays framed on the house. Houses get directional shading plus a ground-contact darkening.
- **Haze and edge.** With a neighbourhood, the stage radius defaults to 450 ft (the existing setting, range 30 to 1000 ft, still overrides it). Geometry past the radius is not drawn, and the haze hides the edge.
- **Lawn.** Off-lot ground takes the lawn tint today: the yard's sampled rectangle, then a flat `distantGround` skirt disc out to 1.4 x the stage radius. With the neighbourhood, the skirt is not built and the neighbourhood terrain starts at the rectangle's edge, coloured by land cover. The rectangle keeps the lawn. The camera-centred grass blades stay inside their current reach.
- **Budget (high tier, 450 ft).** Under 40 draw calls and 150k triangles added, under 8 new programs, no new texture units in lit programs, and under 2 ms frame cost on the owner's desktop at 1080p. Low tier (Pi) drops window bands and uses far cards only. Every number is measured and reported at the gate.

## Pieces

1. **Streets, houses and land.** The one-time fetch with elevation, the kept copy, the metric compile and alignment, Shift surroundings, the drawer status with **Refresh map**, the terrain with land cover, streets, house shells, and woods as a canopy of cheap tree cards. *Once it lands, the owner sees the real street, the neighbours and the slope of the land around the house in the twin, and can refresh or nudge it.*
2. **Real woods, planting and birds.** Near woods become instanced tree models from the existing preset trees, with seasons, wind sway and snow on them, and cards stay in the distance. A little planting goes along neighbour fronts (shrubs, a street tree). A few birds circle and perch, and leave when rain starts. *Once it lands, the view out back reads as real woods through the seasons.*

## Tests and checks

- Python compile tests on fixed synthetic tiles: alignment, lot clipping, roof choice, the DEM datum and lot-edge blend, refresh refused while running, no address or token in the kept file, and graceful fallbacks.
- Node tests for the geometry builders and draw and program counts.
- A Chromium live check on the demo house with a synthetic neighbourhood fixture: the default overview, the building focus, an eye-level view at the street, a night view, rain and snow. Pictures use demo data only.
- Cost table: draws, triangles, programs, compile time and frame time, high and low.

## Out of scope

Detailed neighbour houses, sidewalks and curbs, cars, street lights, and anything that could read as a device's state (window glow and smoke).
