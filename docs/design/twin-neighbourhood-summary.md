# The neighbourhood: revision 6 summary (for approval)

Full design: `docs/design/twin-neighbourhood.md`, section "Revision 6". Pieces 0 to 3 have landed: streets and land, the starter kits, and the 24 styles with the mix.

**Problem.** The styles still read as rectangles, there are no dormers, and the neighbourhood uses only a couple of the editor's features. The cause is that the neighbourhood has its own small house generator, and every editor feature would have to be rebuilt inside it. You asked why we don't use the house generator we already have. This revision does.

**Every style becomes 3 to 5 real house plans.**
- Each is an ordinary twin plan, the same thing you draw in the editor: walls, openings, roofs with dormers and cross gables, porches with their options, chimneys, garage doors, awnings, cladding splits, shutters.
- Most are not rectangles. Each style has at most one plain box, and only boxy styles (foursquare, modern) get one. The rest have front offsets or bump-outs (bays, entry projections, garages forward or back) and a jog or ell at the back.
- Dormer styles (Cape Cod, Dutch colonial, bungalow, craftsman, shingle cottage, Tudor, foursquare, saltbox) show dormers on most plans.
- The style keeps its colours, materials and opening styles.

**Traced from real houses, mostly modern (your rule).** At least 60% of the plans come from 1980 to today, about 25% from 1960 to 1980, and at most 15% from earlier. Modern ones combine real map footprints from recent subdivisions with open-licence street photos, plus published government designs. Builder plans are copyrighted, so they are not copied. Older ones come from public-domain plan books and Library of Congress drawings. Each plan records its source, and the gallery shows it beside that source.

**Fit to each lot.**
- A plan is picked by the map footprint's shape and proportions, then turned to the street and mirrored.
- Walls stretch at set lines rather than scaling, so doors, windows and dormers keep real sizes, within ±25% per axis. Area stays within 15% of the map footprint.
- Each lot varies the plan, mirror, stretch, colours, materials and optional porch, dormers, shutters, chimney and awning.

**Hand path.** Any style's plan opens in the twin editor with every tool. Saving keeps a household copy of the style; the built-in stays.

**What goes.** The neighbourhood's own generator code (volumes, from tasks 27 and 28) is removed before landing. Hand-drawn houses stay exactly as they are.

**Pieces.**
4. **Houses from real plans:** 24 styles × 3 to 5 plans, fit and stretch, Edit in the editor, background building, looks and cost.
5. **Styles from photos:** the photo reader now writes plans.
6. **This house from photos.**
7. **Woods, plants and birds.**

**Estimate.** About 18 h likely, 30 h worst, on top of what's built.
