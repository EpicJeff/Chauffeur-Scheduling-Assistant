# Model collections and anchors: approval summary

Full design: `docs/superpowers/specs/2026-12-01-model-collections-and-anchors-design.md`

**Collections**
- Importing a file with several pieces shows a grid: thumbnail, name, kind and triangles for each, with a
  checkbox. Each kept piece becomes its own library model with its own detail levels. "Keep as one model"
  stays.
- A piece is a child of the first node that branches below the wrapper nodes (Sketchfab's RootNode chain).
- **Split into pieces** on an already imported model in the Library opens the same grid.
- Splitting happens in the browser (export each piece as a GLB, upload through today's route).

**Anchors**
- Each model gets a list of named points, set once in the Library and used by every copy: **light** points
  (point, or spot with a cone; several allowed, each with a share of the output) and one **mount** point.
  Unknown kinds are kept, so door pivots and effect points come later with no migration.
- In the Library's Anchors section: add, click to place, move with a gizmo or type inches. A light point
  or mount point is suggested from the parts and the bounds, but only saved once you accept it.
- Part rows gain **Glows when on**: the part follows the light's live colour and does not cast shadows.
- Existing lamp objects take their light position from the light points instead of the top of their
  bounding box.

**Light fixtures with models**
- Point and spot fixtures gain a **Model** picker. Your placed lights pick a model where they are.
- The device card gains **Add lamp model**: click a wall, ceiling or floor and the mount point snaps flush.
- One switch: the fixture's light drives every light point, and each point takes its share of the output.
- The lamp's shade shadows its own light, except the glowing parts. Fixtures without a model bake exactly
  as today, so no rebake is needed on rollout.
- Argyle can set a fixture's model; every Argyle path has a hand path.

**Not in this build:** doors that open, models on line or area fixtures, a switch per point, effect points.

**Numbers before landing:** programs, draws and triangles on the house with 10 modelled fixtures; split
time for a 50-piece pack. No new texture samplers.

**Order:** collections, anchor record and Library, fixture model field, viewer and bake (shade spike
first), lamp objects and demo shots.
