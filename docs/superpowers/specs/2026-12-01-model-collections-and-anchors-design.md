# Model collections and anchors: design

Status: drafted 2026-12-01 for owner approval. Projects (2) and (3) of the four named in
`2026-11-23-library-models-mode-design.md`: multi-model imports, and anchors with light fixtures that use
models. Doors that open (4) stays a separate build but uses the anchor list designed here.

## Intent

1. **Model collections.** Downloads (Sketchfab packs, SketchUp exports) often hold many models in one
   file. Import the file, see its pieces, and keep the ones you want, each as its own library model.
2. **Anchors.** A model carries named points, set once in the Library and used by every copy:
   - **light** points, where light comes from (one or more);
   - one **mount** point, where the model attaches to a wall, ceiling or floor;
   - an open list of kinds so later work adds door pivots, effect points and sockets without a new
     record format.
3. **Light fixtures with real models.** A light fixture picks a lamp model. The fixture draws the model,
   its light comes from the model's light points, and it attaches by the mount point. The owner's
   existing fixtures pick a model in place; nothing is re-placed.

## Owner decisions

- Both items in one build, one design (2026-12-01).
- Generic anchors: several light points, a mount point, open to other kinds (2026-12-01).
- **One switch for all light points**: the fixture's Home Assistant light drives every point in its
  model (2026-12-01).

## Goals

### A. Collections

1. **Pieces on import.** When an imported file has more than one piece, the import card lists them as a
   grid: a thumbnail, name (from the node name, editable), suggested kind and triangle count for each, with
   a checkbox. Select all / none. "Keep as one model" stays available, so today's behaviour remains.
2. **What a piece is.** Walk down from the scene root through wrapper nodes (a node with exactly one
   child and no mesh, such as Sketchfab's `RootNode` chain). The children of the first node that branches
   are the pieces. A piece with no mesh is dropped from the list. *(Claude's call.)*
3. **Each kept piece becomes its own model.** The browser exports the piece with its world transform
   applied (so unit scales on wrapper nodes carry through), re-centred to bottom centre, as one GLB, and
   uploads it through today's chunked import route. Each then gets its detail levels, parts, thumbnail and
   kind like any import. Textures shared by several pieces are written into each piece's file.
   *(Claude's call: no server-side glTF surgery; the browser already loads every supported format.)*
4. **Split later.** The Library's Models tab gains **Split into pieces** on an imported model with more
   than one piece. It opens the same grid. Kept pieces become new models; the original stays until the
   owner deletes it (today's delete rules apply: refused or archived while placed).
5. **Both import places.** The editor's import card and the Library's Models tab use the same piece grid
   (shared module).

### B. Anchors

1. **Record.** Each model record gains `anchors`: a list of
   `{id, kind, name, at: [x,y,z] in model feet after the size/turn fix, dir: unit vector}`.
   - `light`: `dir` is the main direction of the light. Optional `cone_deg` (10-160) makes it a spot;
     no cone is a point. Optional `share` weights its part of the output (default equal).
   - `mount`: at most one. `dir` points out of the model toward the surface it attaches to.
   - Unknown kinds are kept and ignored, so later kinds need no migration.
   - Anchors join the record's undo/redo/reset state like `fix` and `materials`. Built-ins accept anchors.
2. **Editing in the Library.** The model's properties gain an **Anchors** section:
   - **Add light point** and **Add mount point**; click the model in the preview to place, then move with
     a gizmo or type x/y/z in inches; rename; delete.
   - Light points draw as small bulbs with a direction arrow (and cone for spots); the mount as a plate.
   - **Suggestions** for a model with no anchors: a light point at the centre of parts whose material is
     emissive or named like bulb/light/lamp; a mount point on the bounding-box face that matches the kind
     (back for a sconce shape, top for a pendant, bottom otherwise). Suggestions are shown, never saved
     until accepted.
3. **Glowing parts.** Each part row gains **Glows when on**. A glowing part draws with the fixture's live
   colour and brightness (the same buckets `fixture_glow.js` uses) and is skipped as a shadow caster, as
   `fixture` material parts are today.
4. **Placed lamp objects** (the existing `lamp` kind) use their model's light points for their light
   position instead of today's top-of-bounding-box guess, and their mount point when dropped. Their
   behaviour is otherwise unchanged.

### C. Light fixtures with models

1. **Fixture field.** Point and spot fixtures gain an optional `model` (asset id). With a model, `at` is
   the mount position and the model is turned so its mount `dir` faces into the host surface, then by
   `rotation_deg` about that axis. Line and area fixtures are unchanged in this build.
2. **Emitters.** A modelled fixture resolves to one emitter per light point, positioned and aimed by the
   model's transform. They share the fixture's output by the points' `share` weights. They belong to the
   fixture's entity, so one switch drives all of them, and the bake groups them as it groups any fixtures
   of one entity today.
3. **Editor.**
   - The fixture row gains **Model** with a grid of lamp-kind models (as openings show door models), and
     **No model** to go back to the bare light.
   - The device card gains **Add lamp model**: pick a model, then click a wall, ceiling or floor; the mount
     point snaps to the surface.
   - A modelled fixture keeps following its host when walls and roofs move (`follow_host_moves`).
   - A model with no light points shows "This model has no light points. Set them in the Library." and a
     link to `house/library?model=<id>`; it lights from its mount point until then.
4. **Viewer and panels.** The model draws through the same placed-copy path as other models (detail
   levels, material overrides, shared programs). Glowing parts follow the light's live state.
5. **Bake.**
   - The lamp's own model shadows its own light, except glowing parts, like a real shade. *(Claude's
     call; risk below.)*
   - Light point positions and the model's occluder identity enter the fixture's signature, so moving a
     light point or swapping the model stales only that lamp and the lamps whose reach includes it.
   - A fixture with no model bakes exactly as today: the real household fixture golden must not change.
6. **Argyle.** `add_light_fixture` and `update_light_fixture` accept `model`. Every Argyle path has the
   editor path above.

## Non-goals

- Doors that open (uses `pivot` anchors later).
- Effect points and sockets on models.
- Models on line or area fixtures.
- A switch per light point.
- Editing a piece's geometry, or merging pieces back into one model.

## Constraints

- **Performance** (owner rule; numbers before landing):
  - Modelled fixtures batch like placed models (merge by material after overrides); no program per copy.
  - No new sampler on any lit program (16-unit budget on the owner GPU).
  - Report programs, draws and triangles on the owner house before and after giving 10 fixtures models.
  - Report split time and memory for a 50-piece pack.
- **Bake:** model and anchor changes stale only nearby lamps; no-model fixtures keep today's keys, so the
  rollout needs no rebake.
- **Auth:** anchor and split writes are PARENTS, like other model record writes.
- **Hand paths** for everything; no browser dialogs; works with no Home Assistant; nothing a person can do
  today is removed (single-model import and the `lamp` object stay).
- **Demo shots:** `library-model-pieces` and `twin-lamp-models` with invented data.

## Risks

- **Light point inside closed geometry.** A bulb point sealed inside an opaque shade would bake black.
  Glowing parts are skipped as occluders; the Anchors section warns when a light point sits inside
  non-glowing geometry. A spike task checks this on a real sconce before the bake task.
- **Large packs.** Exporting 50+ pieces in the browser is memory heavy; pieces export one at a time and
  free their buffers.

## Contract (amended 2026-12-01 after approval, by the plan)

Shared modules, written and tested before any job: `services/twin_model_anchors.py` and
`static/twin/model_anchors.js` (tests `test_model_anchors.py`, `test_model_anchors_js.py`).

- **Anchor frame.** `at` is in metres, +y up, origin at the bottom centre of the original's bounds,
  BEFORE the size/turn fix, so changing the fix later moves the anchors with the model. (Replaces "model
  feet after the size/turn fix" above.)
- **Record fields.** `anchors` (validated by `validate_anchors`) and `glow` (part keys, `validate_glow`),
  both in the record's undo state.
- **Fixture shape.** A modelled fixture is a new shape `model` with `at` (the mount point), `model`,
  `mount_normal` (host surface normal, lot frame), `rotation_deg` and `offset_ft`. Picking a model on a
  point or spot fixture converts it to `model` and keeps its id and `at`; **No model** converts it back to
  `point`.
- **Model frame on the layout.** Wherever fixtures are served, the server attaches the derived,
  read-only `model_frame` (`model_frame(record)`: anchors, glow, fix, size) to each modelled fixture.
  Emitter resolution stays synchronous, and the fixture signature changes when anchors, the fix or the
  model change. `validate` drops `model_frame` like `orphaned`.
- **Emitters.** `modelLightSources(fixture, frame)` gives one absolute point or spot source per light
  point, with shares summing to 1, which the existing emitter path weights within the fixture.

## Order of work

1. Collections (piece grid, split, export, upload; Library and editor).
2. Anchor record and Library Anchors section.
3. Fixture `model` field, emitters, editor rows.
4. Viewer and bake, with the occlusion spike first.
5. Lamp objects read anchors; demo shots; measurements.
