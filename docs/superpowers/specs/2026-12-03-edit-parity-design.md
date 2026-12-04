# Edits always show: parity check, safety net, posts and openings

Build 1 of the edit-parity arc. Later builds convert the generator family by family to
recorded-input outputs (queued as hub items when this lands).

## Problem

A local-preview edit settles through `view.settle` (deform buffers in place via
`rebuildLevel`) instead of `view.rebuild`. Kept drags (handles, gizmo, library) skip
even that, yet `editor.js` marks the new plan as drawn (`lastScene`), so an equal server
answer never redraws. Anything the full generator derives from the edited records
(wall holes, trim, ceilings, posts, porch screens, gutters, rain cover, lights) stays
stale until an unrelated rebuild. Known: moving a porch post, moving an opening.

## Rule

**A fast path must produce the same scene as a cold full build of the same plan.**
Until a path is proven, it is followed by a full rebuild of the touched building.

## 1. Scene fingerprint (`static/twin/scene_parity.js`)

- `fingerprintScene(roots)` walks render-layer Mesh / InstancedMesh / LineSegments
  (skips pick proxies, selection and focus overlays, helpers, invisible parents).
- Triangles are split by owner (`snapRanges` pieceId, else mesh piece data, else the
  mesh name) and keyed by owner + material key. Each triangle in world space, rounded
  to 0.001 ft, with normals and the weather attribute; lightmap UVs excluded.
- A bucket hashes its sorted triangle list, so batch order and merge layout do not
  matter. Instances hash matrix times geometry.
- `diffFingerprints(a, b)` returns `{owner, material, kind: missing|extra|changed}`.

## 2. Parity check (`view.verifyParity()`)

Builds the current plan cold (`buildTwin` with no previous, cold yard) off-scene,
waits for assets, fingerprints both, disposes the cold copy, returns the diff.
Editor check mode: a toggle in Settings ("Check every edit"), off by default.
After each settle it runs the check when input is idle and posts any mismatch in the
status bar and console with the edit name and the owners that differ.

## 3. Edit corpus (live Chromium test)

`tests/test_twin_edit_parity_live.py` on the fixture house, Low and High tier. For
each editor op (every op in `local_ops.js` plus the drag paths: wall, joint, room,
opening move and resize, hosted item, fixture, porch post add/move/size/delete, pad,
site shape, pool feature, yard look, roof-free and roof-bearing walls), perform it the
way the editor does (real handlers, kept local preview, server answer), then assert
`verifyParity()` is empty. One case per op; the list of op names is checked against
`local_ops.js` so a new op without a case fails the test.

## 4. Safety net

`settle` takes the op name. Ops proven by the corpus are listed in
`PARITY_PROVEN` (in `scene_parity.js`). Any other op, and every kept drag,
schedules `view.rebuild` for the touched building 600 ms after input goes idle
(cancelled by a newer edit, never during a drag). The kept-drag `lastScene` shortcut
is removed: the editor records a plan as drawn only after the view settles it.

## 5. Fixes

Make posts and openings pass parity: moving or resizing an opening recuts its
wall, trim and reveal; moving or sizing a post updates post geometry, screens, beam
bearing and rain cover. Every further mismatch the corpus finds is fixed here or, if
large, left on the safety net and named in the handoff to the family builds.

## Cost

No change to proven edits. Unproven edits pay one building rebuild after idle
(about 1 to 2.5 s on the owner house, measured). Check mode costs one cold build per
edit and is off by default. No new draws, shaders or texture units.

## Out of scope

Recorded-input generator (later builds), bake/lightmap freshness (already restarts on
settle), viewer page (no edits).

## Pieces (owner 2026-12-04: land a piece and continue)

1. **Edits always show** (v2.499.1038): every corpus op is proven; openings, walls, joints
   and rooms patch with the cold generator; walls that carry a roof regenerate their building.
   The owner can edit anything and see the true result at once.
2. **Roof-bearing walls patch too**: a wall, joint or room edit under a roof regenerates
   only the affected roofs (with their gutters, rain, solar and cover) instead of the
   whole building, so wall moves on the real house stop freezing for seconds.
