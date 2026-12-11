# Plant species editor: the tree generator in the Library

## Goal

Today a planting can only be one of the kit's ten EZ-Tree presets, plus a height and a seed. The generator has many more settings, and none of them can be reached. This build adds a **Plants** section to the Library. There you start from a preset or one of your own plants, adjust every generator setting against a live 3D preview, and save the result as a named **species**, such as "Crape myrtle" or "Boxwood hedge". Each species appears in the editor's plant tiles beside the presets. You drag it into the yard like any plant. Editing a species updates every place it is planted.

The owner chose this over per-plant controls in Properties, because one species is one geometry and one Low card, however many times it is planted.

## What the owner can do when it lands

- Open Library > Plants and see the built-in presets and their own species as tiles with thumbnails.
- **New species from…** any preset or existing species. Name it, and choose tree or shrub and deciduous or evergreen.
- Adjust every EZ-Tree setting with a live, orbitable preview:
  - **Trunk and branches**, per level 0 to 3: levels, angle, children, length, radius, taper, twist, gnarliness, start, sections and segments.
  - **Growth force**: direction and strength.
  - **Bark**: texture (birch, oak, pine or willow), tint, flat shading and texture scale.
  - **Leaves**: texture (ash, aspen, pine or oak), single or crossed cards, angle, count, start, size, size variance, tint and alpha cutoff.
  - **Seed**, with a Shuffle button. A preview-height control sizes the plant against a 6 ft figure.
- See the plant's **cost** live: triangles, leaf cards, and the ratio to Oak Medium. An amber note appears above 1.5x the heaviest built-in preset. It is a warning, not a block.
- Save, rename, duplicate and archive. An archived species leaves the tiles, and plants already placed keep drawing it. Nothing a person can do today is removed, and the presets stay as they are.
- In the editor, drag a species tile into the yard. Properties shows the species name, plus the plant's height and seed as today. **Edit species** opens the Library on it.
- Saving a species in the Library updates the open editor and views when their catalogue refreshes. Placed plants rebuild, Low cards rebake for that species only, and baked lighting is marked out of date only where the species is planted.

## Data

**Species record.** The server stores it as one JSON file per species under the twin data folder, published atomically like household materials. No new database table is added.

```
{ "id": "plant-<12 hex>", "name": "Crape myrtle", "kind": "tree"|"shrub",
  "season": "deciduous"|"evergreen", "base": "<EZ-Tree preset name>",
  "options": { <EZ-Tree TreeOptions subset: bark, branch, leaves> },
  "revision": <int>, "archived": false, "created": ..., "updated": ... }
```

- `options` holds only the keys in the shared range table (below). The server clamps every number into range and rejects unknown keys and enum values. `seed` is not stored: each planting keeps its own seed. `trellis` stays off in this build.
- `base` is a kit preset. It is the fallback look wherever the species cannot be resolved, for example in a house exported without its species, or in an old client.

**Planting piece.** It gains one optional field, `species: "plant-…"`. `preset` stays and holds the species' `base`, so every existing consumer still sees a valid preset: compose, the director, the Low-card fallback and seasons. The renderer uses the species' options when it knows the species, and the base preset otherwise.

**Shared range table.** `chauffeur/static/twin/plant_options.json` lists every exposed setting with its min, max, step, default and label group. The server validator and the Library controls both read it, as `material_defaults.json` already does for materials. The ranges follow EZ-Tree's own UI. Two are tightened for cost: sections at most 20 and segments at most 12 per level.

## Server

- New service `services/twin_plants.py` with `catalogue()`, `get()`, `create()`, `update()`, `duplicate()` and `archive()`. Every write bumps the revision.
- Routes: `GET/POST /api/house/editor/plants`, `PATCH /api/house/editor/plants/{id}` and `POST /api/house/editor/plants/{id}/duplicate`. Each route is parent-gated, like the material routes, and has a rule in `services/auth.py`.
- `GET /api/house/editor/library` adds each unarchived species to `items` (`kind` tree or shrub, `species: true`, `revision`).
- `add_site_item` accepts a species id as `asset`. It sets `species`, `preset = base`, `kind`, and a height of 25 for a tree or 4 for a shrub, with seed 1. An unknown or archived species is refused.
- Updating a placed plant can set or clear `species`. A species must exist when it is set.
- The lighting fingerprint (`twin_lighting_rev.py`) folds in `{species id: revision}` for the species the plan references.

## Renderer

- `presetTree(preset, seed, options?)`: when `options` is given, it starts from the base preset and copies the species options over it, then generates once as today. Branch weights, season leaves and the canopy record are unchanged.
- The yard plant loop resolves `p.species` against the species catalogue, which the page loads with the kit. The appearance key, the material cache key, the Low card key (`plant_card:`) and the card-season key use `species@revision` in place of the bare preset. So one species shares one card and one material set, and an edit invalidates only that species.
- The bake geometry key (`bake/geometry_key.js`) folds in the referenced species revisions, matching the server fingerprint.
- `plantSeason()` uses the species' `season` when it has one.
- Library and editor thumbnails render from the species options.

## Cost

- **Draws:** none extra per plant. A species plant is one branch mesh and one leaf mesh at High, and two card quads at Low, exactly like a preset plant.
- **Triangles:** these depend on the settings. The Library shows them, and the amber note flags heavy species before they are planted.
- **Shaders and textures:** no new programs and no new texture units, because the species reuse EZ-Tree's built-in bark and leaf maps and `standardTree()`'s materials. A tint is a material colour.
- **Bake:** one Low card bake per species per revision.

## Out of scope (later, on request)

- Your own leaf and bark textures.
- Per-plant overrides in Properties.
- Trellis climbers.
- Having compose and the director pick household species.

## Pieces

One piece. An editor whose plants cannot be planted, or a planting path with no editor, gives the owner nothing to use, so there is no earlier break point.

## Tests

- **Server** (`tests/test_twin_plants.py`): create, update, duplicate and archive round-trips; clamping and rejection against the range table; the library listing; `add_site_item` with a species, including an unknown or archived one; the species-revision change in the lighting fingerprint.
- **JS** (node runs): `presetTree` with options differs from the base preset and is deterministic per seed; the yard keys change on a species revision and stay the same when an unrelated species changes; the bake geometry key follows the referenced revisions.
- **Browser** (Playwright, demo data): open Library > Plants, make a species, see the preview and cost update, and save. In the editor, drop it into the yard, edit the species and see the placed plant change, at both High and Low. Then add a demo shot in `tools/demo_capture.py`.
