# Plant species editor: plan

Design: `docs/superpowers/specs/2026-12-11-plant-species-editor-design.md` (approved 2026-12-11). This lands as one piece.

## Contract (task 1, committed by the manager)

- `chauffeur/static/twin/plant_options.json` holds the range table: 58 fields, each with an EZ-Tree TreeOptions path, label, group, min, max, step and int, or enum, color or bool. `chauffeur/static/twin/plant_options.js` is the same table as a JS module.
- `services/twin_plants.py` provides `clean_options(options) -> dict`. It clamps numbers into range and rounds int fields. It raises `ValueError` on unknown paths, bad enums, colours outside 0 to 0xFFFFFF, non-bool bools and non-numbers. Partial input is allowed.
- `static/twin/plant_species.js` provides `cleanOptions` (the same answers), `PLANT_FIELDS`, `PLANT_GROUPS`, `COST_WARN_RATIO`, `plantSpecies(piece, species)` and `plantLookKey(piece, species)`. The look key is `id@revision` for a known species and `piece.preset` otherwise.
- `tests/test_twin_plant_options.py` keeps the two tables and the two cleaners equal.

Species record (server, one JSON file per species):
`{id: "plant-<12 hex>", name, kind: "tree"|"shrub", season: "deciduous"|"evergreen", base: <kit preset>, options: <clean_options output>, revision: int, archived: bool, created, updated}`

A planting piece gains an optional `species`. Its `preset` always holds the species' `base`.

## Task 2: server (Codex)

- `services/twin_plants.py` store, laid out like `twin_materials` with atomic JSON records under `twin_store.DATA_DIR/plants/`. It provides `catalogue(include_archived=False)` returning `{revision, species: [...]}`, `get(id)`, `create(fields, actor)`, `update(id, change, actor)`, `duplicate(id, actor)` and `archive(id, archived, actor)`. `base` must be a kit preset (shrubs + backdrop_trees + specimen_trees). The name is 1 to 60 characters.
- Routes in `main.py`:
  - `GET /api/house/editor/plants`, `POST /api/house/editor/plants`, `PATCH /api/house/editor/plants/{id}` and `POST /api/house/editor/plants/{id}/duplicate`: parent token, like the editor library route.
  - `GET /api/house/twin/plants`: viewer-safe, WALL_OR_SERVICE like the materials manifest. It returns `{revision, species: {id: record}}`, including archived species.
  - Each route needs its rule in `services/auth.py`, and every write bumps the `/api/stream` update the same way `_material_sources_published` does.
- `/api/house/editor/library` lists each unarchived species in `items` as `{id, name, kind, species: true, revision, base}`.
- `add_site_item` (`twin_model_ops.py:2384`) accepts a species id. It sets `species`, `preset = base`, `kind`, height 25 for a tree or 4 for a shrub, and seed 1. An unknown or archived species is refused.
- The planting update path can set or clear `species`. Setting it also sets `preset = base`, and the species must exist. Find the field path through `twin_objects` and `twin_edit`.
- `twin_lighting_rev.lighting_fingerprint` folds in `{species id: revision}` for the species the planting references.
- Tests: `tests/test_twin_plants.py`, with store round-trips, routes through TestClient, auth rules, the library listing, `add_site_item`, the species update and the fingerprint.

## Task 3: renderer (Codex)

- `presetTree(preset, seed, options)` in `static/twin/twin_yard.js`: when options are given, it copies `cleanOptions(options)` over the preset's options before `generate()`.
- `static/twin/plant_watch.js` mirrors `material_watch.js`. It reads `api/house/twin/plants` at view and editor start, keeps `view.plantSpecies` (id -> record), and on a revision change rebuilds only the yard plants whose look key changed.
- In the yard plant loop (`twin_yard.js` about lines 790 to 870), the appearance key, the `plant_card:` card and card-season keys, the `plant:` material cache key and the `cards` map all use `plantLookKey`. `plantSeason` takes the species' `season`.
- `bake/geometry_key.js` `authoredGeometry(plan, species)` folds in the referenced species revisions.
- Editor Library tile thumbnails (`editor/library.js:330`) render from the species options when the entry is a species.
- Node tests, written first: `tests/test_twin_plant_species_js.py`. They check:
  - `presetTree` with options differs from the base and is deterministic per seed;
  - the yard rebuild reuses unchanged plants and rebuilds only the edited species;
  - the Low card is shared by two plantings of one species;
  - the geometry key changes when a referenced species revision changes and stays the same when an unreferenced one does.

## Task 4: Library Plants section and the editor hooks (Gemini)

- The Library page (`static/twin/library_page/page.js` and a new `plants.js`) gets a Plants section with tiles for the kit presets and the household species.
  - **New species from…** any preset or species, with name, kind and season.
  - Controls are generated from `PLANT_FIELDS`, grouped by `PLANT_GROUPS`, with per-level rows for Branches.
  - The live preview uses `library_page/preview.js` and `presetTree`. It has a Seed Shuffle and a preview height beside a 6 ft figure.
  - The cost readout shows triangles, leaf cards and the ratio to Oak Medium, with an amber note above `COST_WARN_RATIO` times the heaviest kit preset.
  - Save, rename, duplicate and archive or unarchive. `?plant=<id>` opens one species.
- In the editor, Properties for a species planting shows the species name and an **Edit species** link to `house/library?plant=<id>`.
- Follow `docs/ui_design_guide.md`, use no browser dialogs, and run `tools/build_tailwind.py` if template classes change.
- Add a demo shot in `tools/demo_capture.py` and its seed data in `tools/demo_seed.py`.
- Gemini runs a Playwright walk on demo data and posts screenshots.

## Task 5: finish (manager)

Independent review, browser check at High and Low (default overview, yard close-up, Library), cost numbers, a `system_capabilities.md` entry, the version bump, then landing.

## Makers

Task 2 goes to Codex, task 3 to Codex, and task 4 to Gemini. Each review uses the other maker. The jobs run one at a time in the order 2, 3, 4, because task 3 needs the task 2 route and task 4 needs both.
