# Addendum: lamp model batching and wall/ceiling lamp objects

Adds two pieces to the approved design (2026-12-01-model-collections-and-anchors-design.md). The owner chose to keep both in this build (2026-12-02).

## D. Lamp model batching (draw calls)

**Today:** each lamp model on a fixture is its own copy. Copies share geometry and shader programs
(1 vs 10 copies: programs flat, geometry flat), but every copy costs its own draw per material, about
+2 draws per lamp. The approved constraint says modelled fixtures batch like placed models; this closes it.

**Design:**
1. The dark parts (every part not marked glow) of all copies of one lamp model, per material and level,
   merge into one mesh, the same way placed models merge today. Per-copy model lighting and weather
   exposure move from per-copy uniforms to the per-vertex attributes placed models already use
   (`mvBrick`, `weatherOpen`), so no new shader variant and no new sampler.
2. Glow parts merge per switch: copies driven by the same light entity share one glow mesh, since they
   light up together. A lamp with its own switch keeps its own glow mesh.
3. Picking, selection outlines, Move and the device card keep working per lamp, through the same
   identity proxies placed models use after merging.
4. Bake and own-shade shadows read the same per-fixture data as now; the merged meshes are a drawing
   change only. The household golden and bake keys do not change.
5. Moving or editing one lamp rebuilds only its model's merged meshes, not the whole house.

**Target, measured before landing on the demo house with 10 sconces:** draws for the lamp models go from
about 20 to about 2 (one dark, one glow when all share a switch); programs unchanged; triangles
unchanged; memory for the merged buffers reported; edit time for moving one lamp reported.

## E. Lamp objects on walls and ceilings

**Today:** a lamp object (an imported model of lamp kind placed as an object) can only be dropped on a
floor or the ground. Built-in furniture can already hang on walls and ceilings.

**Design:**
1. Dropping a lamp model on a wall or ceiling places it there, hosted like wall and ceiling furniture
   (it follows the wall or room when they move).
2. The model's mount point sits on the surface and its mount direction faces into it (the same rule
   lamp fixtures use). Models with no mount point use the bottom centre for ceilings and the back
   centre for walls.
3. Move works along the surface; the card shows the host and height fields like wall furniture.
4. Argyle can place and move them through the same operation (hand path and agent path match).
5. Floor and ground lamp objects are unchanged.

**Fixture or object?** A lamp *fixture* with a model stays the main way to light a room from the house's
real light entity. A lamp *object* is decoration that glows from its light points. This keeps both.

## Order and makers
- Task 9: batching, Codex (test-first), Gemini review with live GPU counts.
- Task 10: wall and ceiling lamp objects, Gemini (editor and visual), Codex review.
- Then measure, look at default overview, focus and close-ups, show the owner, and land.
