# The neighbourhood, revision 2: approval summary

Full design: `docs/design/twin-neighbourhood.md`. This revision changes the houses. Fetch, elevation, terrain, streets and woods stay as approved.

**Why.** Box shells read as impostors. Neighbours must look like they belong in the same neighbourhood as the twin, for any house, at low detail and minimum cost.

**Style read (vision).** The twin is captured (front, rear, two corners, house only), plus the household's house photos if any, plus the plan's numbers and the kit's materials. One metered call goes to the `twin` model pool, the same path as the art director. It returns a fixed style profile:
- the style;
- the storey mix;
- roof forms, pitch and eaves;
- cladding families mapped to kit materials;
- wall, trim and roof colours;
- window spacing;
- garage style;
- stoop frequency;
- landscaping density.

Every field is validated and clamped. With no model, the profile comes from the plan alone. The read runs on the first build and on **Re-read style**, never on its own when the house is edited. A new profile recompiles the houses without a new map fetch.

**Houses.** Each map footprint gets a compact record:
- its real outline, position and ground;
- storeys (the map height, or the profile's mix by area);
- roof sections from the twin's own block split and roof derivation;
- a front wall facing the street, with door, windows, a garage door per the profile, and sometimes a stoop;
- seeded finishes;
- a few foundation shrubs and 0 to 2 front trees.

**What's borrowed.** Outline, position, ground and (where mapped) height are real. Style, colours and openings are inferred from the twin.

**Low-detail builder.** It is not the full generator, so the cost stays fixed:
- extruded walls;
- roofs with real overhangs and a fascia;
- openings as inset quads with trim, with no wall cuts;
- about 300 to 700 triangles per house.

The houses use the twin's own library materials, tinted per house by vertex colour, so they share its look, haze, rain, snow and sun. Everything is merged per material, about 8 to 10 draws for all houses. Shrubs take one instanced draw, and front trees join the woods' cards. Pi: openings on the street side only, no trim.

**Budget (high, 450 ft).** The whole neighbourhood stays under 25 draws, 120k triangles and 1.5 ms. Houses stay under 12 draws and 60k triangles. The build runs under 4 ms per frame slice, never during a gesture. Pi: under 15 draws and 50k triangles. All of it is measured.

**Checks.** Style-read tests with a fake model, compile and builder tests, and a Chrome look on two demo houses of different styles, so their neighbourhoods visibly differ.

**Pieces.**
1. **Streets, houses and land**, now with the style read and the neighbours' limited landscaping.
2. **Real woods and birds.**

**Out of scope.** Full-detail neighbours, editing them, and each neighbour's real colours.
