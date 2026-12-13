# The neighbourhood: revision 5 summary (for approval)

Full design: `docs/design/twin-neighbourhood.md`, section "Revision 5". Revisions 1 to 4 are approved, and pieces 0 to 3 have landed: streets and land, the starter kits, and the 24 styles with the mix.

**Problem.** Every house is still a rectangle. The generator gets only the map footprint's bounding box and keeps every part inside it, so each style is a box with bits attached.

**Kit v2: a house is 1 to 4 volumes.**
- Volumes are main, wing, garage, ell, projection and breezeway.
- Each volume has its own storeys, roof, ridge and floor offset (for split-levels).
- Each sits at a real setback, forward of or behind the main face.
- A style lists a few weighted compositions.

**Fit to the real footprint.**
- L, T and U map outlines are cut into their volumes.
- On other footprints the composition is scaled to match the footprint's area and frontage. Volumes may step out up to 8 ft.
- Old kits convert on load.
- You can edit a style's compositions by hand in the drawer.

**Photos into styles.** The twin's existing photo reader already sees front volumes, storeys, ridges, porches and details. A new step maps its reading to a kit. The model only observes; the code derives the kit. Then:
- "Add a street photo" creates a style that joins the mix;
- the 24 built-in styles are re-read from public-domain photos (Library of Congress HABS and Wikimedia Commons). Only the kits and their source links ship.

**Pieces.**
4. **Houses with real shapes:** volumes, real L, T and U footprints, 24 styles as compositions, the composition editor, the geometry worker, looks and cost.
5. **Styles from photos:** the reader, Add a street photo, and the library re-read from photos.
6. **This house from photos:** per-house kits, the similarity check and edit cards.
7. **Woods, plants and birds.**

**Estimate.** About 14 h likely and 24 h worst on top of the current estimate.
