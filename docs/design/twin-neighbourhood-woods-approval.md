# Woods and plants

Full design: `docs/design/twin-neighbourhood.md`, revision 8.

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
