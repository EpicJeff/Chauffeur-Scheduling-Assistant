# Neighbourhood revision 9: every house uses a traced plan

**Today** only houses within 100 ft of your lot use the traced plans, 12 at most. With 100 ft lots that is one house each side. The rest are plain boxes.

**Proposed:** every house on the street uses a traced plan, in two versions.

| Version | Where | Triangles |
|---|---|---|
| Full | within 100 ft of the lot, as now | 6,800 to 33,800 |
| Light | every other house | 400 to 3,400, about 1,260 on average |

**The light version** is made from the same plan. Walls are solid, windows and doors sit flat on them, flat areas are joined, and faces nobody can see from outside are removed. Colours, roofs, porches, railings and lit windows stay. It looks better than the Library's reducer did with three to ten times fewer triangles, so there is no middle version.

**How it gets there:** a tool makes the light houses ahead of time and they ship with the app, about 31 KB each zipped, 1.2 MB for all 39. The browser only stretches them to the lot, which took 40 to 300 ms for most of them. A full house took 7 to 15 s on this busy PC.

**When no plan in the style fits the lot,** the house borrows one from another style in your mix that does fit, then from any style. Six styles have no plans yet (Georgian, minimal traditional, prairie, pueblo, saltbox, Spanish revival), so their lots always borrow, and the style list will say so. A very small house gets the closest plan shrunk by up to 20%. Anything smaller, such as a shed, stays a plain building.

**Cost**, demo street with 100 ft lots, High, 17 houses drawn:

| | Today | Every house traced |
|---|---|---|
| Houses with a traced plan or full build | 1 | 17 |
| Neighbourhood triangles | 163,000 | 183,000 |
| Neighbourhood draws | 23 | 28 |
| Houses' share of a frame | 0.4 to 1.5 ms | 1.3 to 3.4 ms |

Frame times are from one run on a busy PC, so treat them as rough. I measure again on a quiet PC before landing. Budget: 450,000 triangles and 30 draws on High.

**Pieces**
1. **High and Medium:** every house on your street is a real house.
2. **Low and Baked:** the same light houses in plain colours, aiming for two draws in total. Not tried yet, so you see pictures before I build it.

**Faults to fix in piece 1:** small white specks on sunlit siding seen from above (an old fault, now on more houses), a thin strip on one garage roof, two windows the tool could not place, and sliding doors without their middle bar.

**What changes for you:** many lots change house once, because they get a real plan. Your saved mix stays as it is.
