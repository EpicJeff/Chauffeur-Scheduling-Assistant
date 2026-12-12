# The neighbourhood: revision 4 summary (for approval)

Full design: `docs/design/twin-neighbourhood.md`, section "Revision 4".

**Problem.** Houses generated with no reference lack variety and character. The generator's vocabulary is thin: 6 massing shapes, 4 roof kinds, metal roofs only, no shingle or lap siding.

**One spec, the style kit.** Massing parts, roof form and pitch per part, cladding per facade and storey, openings per facade, chimney, porch, garage, palette, with seeded ranges. Every house is built from a kit.

**Three sources of kits.**
1. **Built-in library.** About 24 North American styles: ranch, split-level, Cape Cod, colonial, Dutch colonial, saltbox, craftsman, foursquare, Tudor, mid-century, farmhouse, suburban and others. Authored once from public-domain photos; kits only ship.
2. **Your twin's style read.** It now picks a weighted mix of library kits. The mix shows in the drawer and you can edit it by hand.
3. **Your photos.**
   - Add a typical house as a new street style.
   - Or attach 1 to 3 photos to a specific neighbour. That house is then built from its own photo-read kit, on its real footprint, at full detail.
   - A similarity check renders it from the photo's viewpoint and corrects it (up to 2 rounds). The gate: blind photo-matching at 80% or better.
   - Every kit and photo house has a hand edit card.
   - Photos stay on this PC, apart from the vision call.

**Generator additions.** Gambrel and saltbox roofs, chimneys, split cladding per wall (for example brick to the sill), shutters, and shingle, tile and lap-siding materials. Each is a normal editor piece you can use on your own house too.

**Checks.**
- I build it against your real house and describe it in words; no pictures, because shown pictures use demo data only.
- A new, more complex demo house for the pictures I post.
- A gallery of every kit.
- The cost budget as before.

**Pieces.**
1. **Streets, houses and land:** the library, the generator additions, and the twin-picked mix.
2. **Your neighbourhood from photos.**
3. **Woods, plants and birds.**
