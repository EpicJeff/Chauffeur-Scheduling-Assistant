# The neighbourhood: approval summary

Full design: `docs/design/twin-neighbourhood.md` (slice 5 of the approved environment design; real elevation per the owner, 2026-12-11).

- **Fetched once, kept.** The existing Mapbox lookup is reused, plus 1 to 4 elevation tiles. The result is saved in local feet only (no address, coordinates or token) in its own file, with no expiry. It is fetched again only on a new home address or **Refresh map** in the viewer drawer. The drawer shows what loaded and what is missing. With no map, the twin is today's stage.
- **True positions.** A new compile in feet, turned to the map's north (or the dial override). The map's footprint of the house is matched to the drawn house, and **Shift surroundings** fixes any offset that is left. Map buildings and roads inside the drawn lot are dropped. The lot is the owner's.
- **Real elevation.** Elevation is a 6 ft grid relative to the house's ground (datum 0). A 30 ft band outside the lot line blends from the lot's own ground to the real slope, so the lot never moves. Houses and streets sit on the land.
- **Houses.** Real outlines, with the map's height where it has one and otherwise 1 or 2 storeys by size. 6/12 gable or hip roofs. Houses guessed from house numbers draw paler, so they read as guesses.
- **Rendering.** Batched: terrain with land cover, streets, walls, roofs and tree cards, all in their own small shaders. The lit programs are full and are not touched. They get haze, sun and sky, cloud shadow, wet and snow, and seasons. The neighbourhood does not use the house's sun shadow map. The stage radius defaults to 450 ft when a neighbourhood exists (the setting still overrides it).
- **Budget (high, 450 ft).** Under 40 draws, 150k triangles, 8 new programs and 2 ms frame time. No new texture units. Low tier is cheaper. All of it is measured and reported.

**Pieces**
1. **Streets, houses and land.** The fetch with elevation, the kept copy, alignment and Shift, Refresh, terrain, streets, house shells, and woods as cheap tree cards. *You see your real street, neighbours and slope in the twin.*
2. **Real woods, planting and birds.** Near woods become preset tree models with seasons, wind and snow. Light planting goes along neighbour fronts. Birds leave when rain starts. *The view out back reads as real woods through the seasons.*

**Checks.** Python compile tests on synthetic tiles, node geometry and count tests, and a Chromium look on the demo house with a fake neighbourhood (overview, building focus, eye level at the street, night, rain, snow). There's a cost table for high and low.

**Out of scope.** Detailed houses, sidewalks, cars, street lights and window glow.
