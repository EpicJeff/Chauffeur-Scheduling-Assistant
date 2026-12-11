# Plan: imported models, solid parts drawn see-through

Design: `imported-model-false-transparency.md` (approved 2026-12-11, v4).

## Task 1 (Codex): alpha-source rule and loader hook

- New `static/twin/alpha_source.js`:
  - `imageCanCarryAlpha({ mimeType, uri, bytes })` returns `false` for JPEG
    and for PNG colour type 0 or 2 with no `tRNS` chunk before `IDAT`; `true`
    for PNG colour type 3, 4, 6 or any PNG with `tRNS`; `null` (unknown) for
    anything else (WebP, KTX2, missing bytes).
  - `opaqueGltfMaterials(gltf)` (async) returns a `Set` of glTF material
    indices that are MASK/BLEND in the file but have no possible alpha source
    (factor alpha 1 for BLEND, at or above cutoff for MASK; no texture
    extension on the base map; base map image cannot carry alpha). Image
    bytes come from `parser.getDependency('bufferView', i)`, a `data:` URI,
    or a fetch of the resolved resource URL (only for `.png`; JPEG is decided
    by name/mime alone). Cached per resolved image URL for the page's life.
  - `makeOpaque(material)` sets `alphaTest = 0`, `transparent = false`,
    `depthWrite = true`, `opacity = 1`, `userData.alphaMode = 'opaque'`.
- `twin_library.js` `loadModel`: for imported glTF/GLB sources, run the rule
  before `stampParts`, mapping three materials to glTF indices with
  `parser.associations`. Mesh vertex colours with an alpha channel keep the
  file's mode. Transmission materials are never touched.
- Generated `lod*.glb` levels: levels exported before this fix still say
  MASK on exporter PNGs. When loading a level, apply the decision from the
  source file by `partKey` (source glTF JSON and PNG headers only, cached per
  asset), so existing levels are fixed without regeneration.
- `library_page/gltf_import.js` `readGltfMaterials`: the same rule, so a glTF
  material imported into the material library is `opaque` instead of
  `cutout`/`blend` when its image cannot carry alpha.
- Tests first: new `tests/test_twin_alpha_source_js.py` (rule unit cases with
  generated PNG/JPEG bytes) plus cases in `tests/test_twin_library_models_js.py`
  (real loader path) and `tests/test_twin_gltf_material_js.py`.

## Task 2 (Gemini): independent review

## Task 3 (me): look check, version bump, capabilities entry, land

Invented model shaped like a grill island: stone MASK on RGB PNG over a
cabinet. Default overview, focused, close-up; before and after.
