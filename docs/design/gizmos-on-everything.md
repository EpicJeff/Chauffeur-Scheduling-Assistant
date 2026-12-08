# Gizmos on everything

Hub items: gizmos-on-everything, standard-3d-tool-gizmos. Owner call 2026-12-07: placed things **and** structure.

## Goal

Every selected piece that can move, turn or scale gets a standard 3D transform gizmo in the viewport, styled like Unreal / Maya:
X red, Y green, Z (up) blue. Structural corner and edge handles stay for reshaping; the gizmo moves, lifts, turns and scales the piece as a whole.

## The gizmo

- **Real 3D, drawn in the scene.** A three.js overlay group rendered after the scene with depth test off, at a constant screen size
  (perspective: scaled by camera distance; ortho: by zoom). Unlit `MeshBasicMaterial`, no textures. Replaces the DOM-span gizmo in `gizmo.js`.
- **Axes.** Plan x = red, plan y = green, height = blue. **World/Local** toggle on the rail (Local = the piece's yaw plus its building's rotation). Default World.
- **Move:** three arrows, three plane squares (XY, XZ, YZ), and a centre ball that does today's free move on the ground.
- **Rotate:** a blue Z ring (yaw) always; red X and green Y rings only where the piece holds a tilt. A swept arc and a typed angle show during the drag.
- **Scale:** cube-tipped axes per axis the piece holds, plus a centre cube for uniform scale.
- **Hover** turns the handle yellow; the active axis shows a thin infinite guide line during the drag.
- **Unsupported axes are hidden**, not greyed out.
- Snapping, Shift for free, typed values, Escape to cancel and undo all stay as they are today: one history step per drag.
- **Ortho views** show only the two axes in the view plane (plus the ring facing the camera). **Game view** hides the gizmo: it lives in the editor overlay layer from build fe689f.
- **Multi-select** keeps today's group rules (move X/Y, yaw, uniform scale) with the new look.

**Cost:** nothing while nothing is selected. With a selection: one overlay pass of at most 16 draws, 0 texture units, and no new shader programs
(basic material, warmed with the editor). Hover hit-tests raycast at most once per pointer move against about 10 picker meshes.

## What each piece can take

| Piece | Move | Lift (Z) | Turn | Scale |
|---|---|---|---|---|
| Point / spot light | X Y | height | yaw (spot keeps its aim) | - |
| Model lamp | X Y | height | yaw + tilt (mount direction) | uniform (new) |
| Line / area light | X Y (whole run) | height offset | yaw about centre | - |
| Effect (fire, water) | X Y | height | yaw (line runs only; point effects hold no facing) | - |
| Device (sensor, camera, etc.) | along its host | height | yaw | - |
| Item / anchor | along host / X Y | elevation | yaw + tilt when free and without a linked device; hosts/devices/parking anchors yaw only | uniform + per axis |
| Yard planting, furniture | X Y | elevation | yaw + tilt for furniture, imported planting and procedural presets (all tiers); undrawn planting yaw only | uniform + per axis |
| Yard shapes (terrace, pool, spa, path, fence, fire pit, hardscape) | X Y | elevation where held | yaw | X Y |
| Building | X Y | base | yaw | - |
| Room / porch | X Y | floor offset | - | - |
| Wall | across its line | - | - | - |
| Opening | along its wall | sill | - | width (X) |
| Roof (every roof) | X Y | plate | - | - |
| Porch post, porch stair | X Y | - | - | - |
| Stair | X Y | - | yaw | - |

The contract below makes this table code. Where a field does not exist yet (model lamp scale, items' tilt), the piece that adds it says so.

## Architecture

- `static/twin/editor/transform_caps.js` (contract, written first with tests):
  - `transformCaps(plan, ref)` returns `{ frame: { origin, yaw, building }, move: {x, y, z}, rotate: {x, y, z}, scale: {uniform, x, y, z} }`.
  - `transformOperation(plan, ref, delta)` returns the existing plan operation for a delta (`set_object`, `move_hosted`, `update_light_fixture`,
    `update_effect_fixture`, `move_building`, `rotate_building`, `move_room`, `move_wall`, `move_roof`, `resize_opening`, `set`, site ops).
    No new server operations except the new fields named below.
- `static/twin/editor/gizmo3d.js`: draws the gizmo, hit-tests it, and runs drags against `transformCaps`/`transformOperation`.
  It keeps the current preview paths (`rebuildLevel`, drag outline, `applyLocal`).
- One gizmo instance. The fixture card's second instance in `fixtures.js` goes away.

## Pieces

1. **New gizmo on placed things.** Lights, model lamps, line and area lights, effects, devices, items and yard pieces get the 3D gizmo,
   including height and the model lamp's tilt and scale. *The owner can select any fixture and move, lift, turn or scale it in the viewport.*
2. **Structure.** Buildings, rooms, porches, walls, openings, every roof, porch posts and stairs, as in the table.
   *The owner can move, lift and turn structure with the same gizmo.*
3. **Full tilt for models.** New `tilt` (pitch, roll) on items and yard furniture/planting models, carried through the renderer, bake fingerprint,
   Properties and Argyle. *The owner can lay a model on its side or lean it.*

## Out of scope

- Changing what the corner and edge handles do.
- Pivot editing (the gizmo sits at today's centre for each piece).
