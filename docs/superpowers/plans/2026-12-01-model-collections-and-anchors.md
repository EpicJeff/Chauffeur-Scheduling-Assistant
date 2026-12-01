# Model collections and anchors: plan

Design: `docs/superpowers/specs/2026-12-01-model-collections-and-anchors-design.md` (approved 2026-12-01;
see its Contract section). Contract committed first: `services/twin_model_anchors.py`,
`static/twin/model_anchors.js`, `tests/test_model_anchors.py`, `tests/test_model_anchors_js.py`.

Tests run from `chauffeur/` as `python tests/<file>.py` with `HA_BASE_URL` unset. Every brief names its
test files one by one. Implementers do not commit, bump or push.

## Task 1. Collections (Gemini)

- New `static/twin/model_pieces.js`:
  - `findPieces(root) -> [{node, name, triangles}]`: walk down wrapper nodes (one child, no mesh); the
    children of the first branching node are the pieces; drop mesh-less pieces. A file with one piece
    returns one.
  - `exportPiece(node) -> Promise<ArrayBuffer>`: clone, bake the world matrix into the clone, export a
    binary GLB with `GLTFExporter` (keep `userData` extras), free the clone.
- New `static/twin/library_page/piece_grid.js`: `pickPieces(host, pieces, {signal}) -> Promise<[{piece,
  name, kind}] | 'whole' | null>`: thumbnail (`thumbnail()` from `model_levels.js`), editable name,
  suggested kind (`suggestKind`), triangles, checkbox; Select all / none; **Keep as one model**; Cancel.
  At most 200 rows; thumbnails render lazily.
- Wire into `editor/imports.js` (after the upload loads and `findPieces` returns more than one) and the
  Library Models tab import in `library_page/models.js`. Kept pieces export one at a time and go through
  `uploadFiles` as new imports, then the normal accept path (PATCH name, kind, size, triangles; levels
  queue). The original upload is deleted unless **Keep as one model** is chosen.
- Library: **Split into pieces** on an imported (not built-in) model whose original has more than one
  piece: the same grid; the original stays.
- Tests first: `tests/test_model_pieces_js.py` (node): wrapper chain walk; mesh-less piece dropped;
  a scaled wrapper (0.01) carries into the exported piece size; exported GLB re-loads with the same
  triangle count.
- Browser check with a generated 5-piece GLB (invented geometry): import in the Library and in the editor,
  keep 2, both appear with levels; Split on an existing model.

## Task 2. Server records and fixture shape (Codex)

- `services/twin_model_records.py`: `anchors` and `glow` join `EDITABLE` and `STATE_FIELDS`, validated by
  `twin_model_anchors.validate_anchors` / `validate_glow(value, record['parts'])`; built-ins accept them;
  undo/redo/reset cover them; a parts change drops glow keys that no longer exist.
- `services/twin_fixtures.py`:
  - `_SHAPES['model'] = {'at', 'model', 'mount_normal', 'rotation_deg', 'offset_ft'}`; `model` is an
    asset id (`twin_model_records.canonical_asset_id`), `mount_normal` a unit vector (normalised, nonzero,
    default `[0,0,1]`); `validate` pops `model_frame`.
  - `attach_model_frames(fixtures_map)`: adds `model_frame` from `twin_model_anchors.model_frame(record)`
    to each `model` fixture (None when the record is missing: the fixture still lights from its mount).
  - Call it in `live_layout` (so `light_fixtures_signatures` change with anchors, fix or model) and at the
    plan serving sites that copy `light_fixtures` (`twin_model.py` ~697, `twin_model_bridge.py` ~821).
  - `follow_host_moves` keeps a `model` fixture's `at` on its host like a point.
- Argyle: the house ops path (`twin_model_ops.py`) accepts `shape: 'model'` through
  `add_light_fixture`/`update_light_fixture`; update the tool description where fixture shapes are listed.
- Auth: no new routes expected; if one is added it gets a rule in `services/auth.py`.
- Tests first: extend `tests/test_twin_model_records.py` (anchors/glow round trip, undo, refusals, glow
  pruned on parts change), `tests/test_twin_fixtures.py` (model shape validate, model_frame dropped on
  save, signature changes on an anchor edit, missing record), `tests/test_model_anchors.py` stays green.

## Task 3. Library Anchors section and glowing parts (Gemini)

- New `static/twin/library_page/anchors.js` mounted by `library_page/models.js` in the properties panel:
  list; **Add light point**, **Add mount point**; click the model in the preview to place (raycast hit,
  stored in the model frame by inverting the preview's fix and bottom-centre offset); x/y/z fields in
  inches; direction presets (down, up, out, back) plus spot cone; share; rename; delete. Saved through the
  existing model PATCH with revision, so Library undo/redo covers it.
- Markers in `library_page/preview.js`: bulb sphere + arrow (+ cone outline for spots), mount plate. Editor
  overlay only, not in any lit program.
- Suggestions (`suggestAnchors(model, kind)` in `anchors.js`, pure over a loaded model): a light point at
  the centre of glowing/emissive or bulb/light/lamp-named parts, else the bounds centre; a mount on the
  back face for wall-ish proportions, top for pendants, bottom otherwise. Shown with **Use suggestion**.
- Warning when a light point sits inside non-glowing geometry (ray test in 6 directions all hit).
- Part rows gain **Glows when on**, saved as the record's `glow`.
- Tests first: `tests/test_model_anchor_suggest_js.py` (node: suggestions on synthetic models; model-frame
  round trip of a clicked point under a height fix and quarter turn using `copyPoint`).
- Browser check: place two lights and a mount on a demo sconce; reload; undo.

## Task 4. Fixtures draw their model and light from its points (Codex)

- `static/twin/live/emitters.js`: `resolveFixture` lifts `at` for `model`; `resolveEmitters` expands a
  `model` fixture through `modelLightSources(resolved, f.model_frame)` into point/spot rows whose weight is
  the fixture's weight times each source's share. No-model fixtures are untouched.
- Placed copy: modelled fixtures join the placed-model path as copies with id
  `fixture-model:<fixture id>`, transform from `fixtureModelTransform` (feed it from `placedCopies` in
  `bake/model_occluders.js` or its live counterpart; find the single place copies are listed). Glow parts
  draw with the fixture's live colour and brightness through the `fixture_glow.js` material buckets.
- `static/twin/editor/fixtures.js`: point/spot/model rows gain **Model** (grid of lamp-kind models,
  as `object_shelf.js` shows door models) and **No model**; the device card gains **Add lamp model**
  (pick a model, click a surface: `at` = hit point, `mount_normal` = hit face normal in the lot frame).
  A model without light points shows the Library hint and link. Move keeps `mount_normal` from the new hit.
- Tests first: extend `tests/test_twin_fixture_lights_js.py` (expansion, weights, no-model unchanged),
  `tests/test_twin_fixture_editor_js.py` (model row ops, Add lamp model op shape, No model converts back).

## Spike (Claude, before Task 5)

Bake one sconce with a closed shade and a glowing glass part in headless GL (the owner-house proof method,
demo data) and check the lamp lights the wall, with and without the glow part skipped.

## Task 5. Bake (Codex)

- Fixture model copies enter `placedCopies` occluders and the per-lamp `occluderHash`; parts in the
  record's `glow` are skipped like `fixture` material parts (`bake/model_occluder_meshes.js`,
  `model_parts.occluderInputs`).
- `bakeLights` groups expanded emitters per entity as today; the lamp's own copy is an occluder of its own
  light (the shade casts).
- Editor grid check and viewer status agree (same inputs).
- Tests first: extend `tests/test_twin_bake_model_occluders_js.py` and `tests/test_twin_bake_fixtures_js.py`;
  the real household fixture golden must not change.

## Task 6. Lamp objects read anchors; demo shots (Gemini)

- `bake/runtime.js` `objectLightsOf` (and the live object-lamp position) use the model's light points
  (centroid, or one light each with the object's entity) instead of the bounding-box top when the record
  has them; mount point used when dropping a lamp object on a wall or ceiling.
- `tools/demo_capture.py` shots `library-model-pieces` and `twin-lamp-models`, fake data in
  `tools/demo_seed.py` (invented models only).
- Tests: extend the object lamp test that covers `objectLightsOf` (find it by name in the brief).

## Task 7. Checks and landing (Claude)

Measure programs, draws, triangles with 10 modelled fixtures on the owner house (numbers only, no owner
pictures); split time for a 50-piece pack; browser look checks (default overview, focus, close-up); bump,
`system_capabilities.md` entry, final review, land.
