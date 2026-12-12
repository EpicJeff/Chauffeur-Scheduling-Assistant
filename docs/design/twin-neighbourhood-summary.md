# The neighbourhood, revision 3: approval summary

Full design: `docs/design/twin-neighbourhood.md` (section "Revision 3"). This revision changes the neighbour houses and their plants. Fetch, elevation, terrain, streets, the style read and Shift surroundings stay as built.

**Why.** The lightweight shells repeat one look and are too plain, and the stand-in trees and shrubs do not belong with the twin. Neighbours must be the twin's own kind of house, with variety, and still be cheap.

**Houses: the twin's generator, decimated and reused.**
- From the style read, about 16 **house types** per neighbourhood. They vary in size, outline (box or L), storeys, roof form, porch, garage, cladding and window rhythm.
- Each type is a real twin plan built once by the twin's own generator, **outside only**. Interiors, lights and fittings too small to see are dropped. Materials collapse to at most 8 slots: cladding, roof, trim, glass, door, garage door, foundation and porch.
- Each slot is decimated with the meshoptimizer simplifier (the one model import uses). Measured on the demo cottage: 10.7k triangles become 5.0k, 2.4k, 0.9k or 0.44k, in about 30 ms.
- Every real footprint gets the type that fits it best: rotated to its street, scaled within 10% and sometimes mirrored. Each house also gets its own wall, trim and roof colours from the style's palette. Next-door houses never share both type and palette.
- The **nearest dozen** houses are each built from their own real outline.
- Detail by distance from the stage centre: inside 150 ft, the decimated mid level; 150 to 300 ft, the light level; beyond 300 ft, today's simple shells, which already read well in the haze.
- Drawing: one batched draw per material slot across all houses and types, so draw calls stay flat.

**Night.** About a third of the houses light a few windows, as now (seeded, never a device's state).

**Trees and shrubs: the twin's own plants.** Front trees and foundation shrubs use the twin's preset trees and shrub species: 3 tree and 2 shrub variants, generated once, decimated and instanced, with seasons. The woods stay as cards until piece 2, which reuses these variants.

**Budget (high, 450 ft, dense test of 465 houses).** Whole neighbourhood under 30 draws, 450k triangles and 2 ms per frame. The owner's PC is limited by draw calls, not triangles. Generating the house types must never stall a frame: at most 4 ms per slice, never during a gesture. If the generator cannot be sliced, it runs in a worker or the results are cached. The first-view build time is measured and reported. **Low (Pi):** under 15 draws and 80k triangles: the light level inside 150 ft, simple shells beyond, 4 material slots, 1 tree and 1 shrub variant. Every number is measured.

**Checks.**
- A before/after picture of one house type at each level, shown to you before the rest is built.
- Then the street on two demo styles: overview, eye level, close, night and snow, on high and low.
- The cost table.

**Pieces.**
1. **Streets, houses and land.** Now with these houses and plants.
2. **Real woods and birds.**

**Out of scope.** Editing neighbours, each neighbour's real looks, camera-driven detail switching (detail is set when the stage builds), and interiors.
