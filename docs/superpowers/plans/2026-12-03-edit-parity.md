# Plan: edit parity (build 1)

Design: `docs/superpowers/specs/2026-12-03-edit-parity-design.md`. Paths below are under `chauffeur/`.
Jobs run one at a time; each later task builds on the committed earlier ones.

## Task 1. Fingerprint, diff, verifyParity (Codex)
- New `static/twin/scene_fingerprint.js`:
  - `fingerprintScene(roots, { skip } = {})` -> `Map<bucketKey, {owner, material, hash, triangles}>`.
    Walks visible Mesh / InstancedMesh / LineSegments under each root (any ancestor
    `visible === false` skips), skipping layer `PICK_LAYER` (31) objects and anything with
    `userData.selectionKey`, `userData.focusOverlay`, `userData.helper` or `skip(object)` true.
  - Owner per triangle: `snapRanges` range with `buildingId:pieceId`, else
    `userData.buildingId:userData.pieceId`, else the object's name path from the root.
  - Material key: `material.userData.key ?? material.name ?? material.type` plus color hex,
    `transparent`, `opacity`, `map?.uuid`-free (never ids or uuids).
  - Triangle record: world-space positions (rounded 0.001), normals (0.01), and the
    `weatherOpen` attribute if present (0.01). Lines hash segments. Instances apply
    `instanceMatrix`. Sort records, hash with FNV-1a 32 over the joined string.
  - `diffFingerprints(a, b)` -> `[{owner, material, kind: 'missing'|'extra'|'changed'}]`, sorted.
  - `export const PARITY_PROVEN = new Set([])` (Task 3 fills it).
- `static/twin/twin_view.js`: `view.verifyParity()` -> builds `buildTwin(plan, kit, tier,
  {showAnchors, viewing: !editor, previous: null})` plus a cold `buildYard` (no previous,
  no reuse) off-scene, awaits `ready`, fingerprints the live `twin.root` (yard included)
  and the cold root, disposes the cold copy without touching shared materials, returns
  `{ok, diffs}`. Serialized: a second call waits for the first.
- Tests first: `tests/test_twin_scene_fingerprint_js.py` (node, rig of
  `test_twin_building_reuse_js`): batch order does not change the hash; a moved vertex,
  a changed material, a hidden mesh each show as one diff with the right owner; a fresh
  mount has `verifyParity().ok`; a full `view.rebuild` of an edited plan is ok.

## Task 2. Check mode in the editor (Codex)
- `templates/house_editor.html` `#editor-settings`: checkbox "Check every edit", stored in
  localStorage `twin-check-edits`. `editor.js`: after each `settleView`/`renderScene`,
  when on and input idle 600 ms, run `view.verifyParity()`; mismatch -> status bar text
  `Edit check: <label> left <n> pieces stale` + console table of diffs. Rebuild Tailwind if classes change.
- Test: extend `tests/test_twin_edit_queue_editor_js.py` or a new node test for the toggle wiring.

## Task 3. Safety net and corpus (Codex)
- `editor.js`: remove the kept-path `lastScene` shortcut (record a plan as drawn only after
  the view settled it); pass `op` to `settleView`/`view.settle`.
- `twin_view.js` `settle`: if `op` not in `PARITY_PROVEN`, or the call follows a kept drag,
  schedule `view.rebuild(plan)` for the touched building 600 ms after the last edit
  (cancel on newer settle; never while `tools.dragging()`); `force` that building only
  (mark its model stale).
- Corpus: `tests/test_twin_edit_parity_js.py` (node, real generator): for every op in
  `local_ops.js` (list parsed from source and compared with the case table) apply the op
  locally, `settle` with the safety net disabled, then `verifyParity()`. Record pass/fail
  per op; passing ops go into `PARITY_PROVEN`; failing ones are reported, not hidden.
- Live: `tests/test_twin_edit_parity_live.py` (Chromium): opening drag, post drag, wall
  drag with the real handlers; after the answer and the safety net, `verifyParity().ok`.

## Task 4. Opening parity (Codex)
Moving/resizing an opening recuts wall hole, trim, reveal, sill/head; cases pass; add to
`PARITY_PROVEN`.

## Task 5. Porch post parity (Gemini)
Move/size/add/delete post updates post geometry, screens, beam bearing, rain cover;
cases pass; add to `PARITY_PROVEN`.

## Task 6. Remaining corpus failures (Codex)
Small fixes here; large ones stay on the safety net and are listed for the family builds.

## Task 7. Ship (Claude)
Capabilities entry, version bump, final review, land, queue the family builds.

Reviews: Gemini reviews Codex work, Codex reviews Gemini work.
