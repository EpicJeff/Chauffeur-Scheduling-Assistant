# Plant species editor: summary for approval

Full design: [2026-12-11-plant-species-editor-design.md](2026-12-11-plant-species-editor-design.md)

**What you get.** Library > Plants. You start from any preset or one of your species and adjust every EZ-Tree setting against a live, orbitable preview:

- **Branches**, per level 0 to 3: angle, children, length, radius, taper, twist, gnarliness, start, sections and segments.
- **Growth force.**
- **Bark**: texture, tint and scale.
- **Leaves**: texture, crossed or single cards, count, size, angle, tint and cutoff.
- **Seed**, with a Shuffle button.

Save the result as a named species: tree or shrub, deciduous or evergreen. It shows up in the editor's plant tiles, and you drag it into the yard like any plant. In Properties, the plant's **Edit species** button jumps back to the Library. Editing a species updates every placed plant of that species. Archiving hides the species from the tiles, and placed plants keep drawing.

**Cost, shown live.** The editor shows triangles, leaf cards and the ratio to Oak Medium. An amber note appears above 1.5x the heaviest preset. It warns but never blocks.

**Data.** Each species is one JSON record on the server: name, kind, season, base preset, and clamped generator options. A placed plant gains an optional `species` field and keeps `preset` as the fallback, so compose, the director, old exports and seasons keep working. One shared range table drives both the server's validation and the Library's sliders.

**Renderer.**
- `presetTree` takes the species options.
- Plant, card and material caches key on `species@revision`, so one species means one geometry set and one Low card, and an edit rebuilds only that species.
- The bake key and the server lighting fingerprint fold in the revisions of the species in use. Lighting goes out of date only where an edited species is planted.

**Cost to the frame.**
- No extra draws per plant.
- No new shaders.
- No new texture units, because the species use EZ-Tree's built-in bark and leaf maps.
- One Low card bake per species revision.

**Not in this build.** Your own leaf or bark textures, per-plant overrides, trellis climbers, and compose picking your species.

**Pieces.** One. An editor without planting, or planting without the editor, leaves you nothing to use.

**Checks.**
- Server tests: store, clamping, library listing, planting a species, and the fingerprint.
- Node tests: the generator with options, and the cache and bake keys.
- A Playwright walk on demo data: make a species, plant it, edit it, and see it change at High and Low. Plus a demo shot.
