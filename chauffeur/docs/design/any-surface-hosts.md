# Any house surface hosts items

Owner rule (2026-12-19): every surface that is part of the house can host an item. A TV or artwork on a built-in's panel, a lamp on a porch post, a sconce on a porch fireplace. No one-off host kinds from here on.

## Today

Items host on walls, room floors and ceilings, roofs, dormers, the ground, yard rooms and room fireplaces. Each one has its own host key and its own point rules, in JS (`twin_hosts.js`) and Python (`services/twin_model_hosts.py`). Everything else is skipped by the Library drop and by drag-move: porch fireplaces, porch posts, stairs and doors, cabinet runs, built-ins and islands.

## Design: one piece host

A new host type, kept beside the existing ones:

`host: {piece: {kind, id, porch?}, at: [x, y, z], normal: [x, y, z]}`

- `at` and `normal` are in the **piece's own frame**: its origin and rotation in the building plan. They are taken from the pick ray's hit point and face normal, so any face of any mesh works. No per-face modelling is needed.
- Each structural kind registers one **frame resolver**, `pieceFrame(building, ref) -> {origin, rotation, level}`, built from the same fields its geometry uses. One table in JS, with a matching table in Python.
- **Moving or rotating the piece** carries its items, the same way a scene-graph parent does.
- **Resizing** (a run gets deeper, a fireplace gets wider): when the generator builds, it casts a short ray from just outside the stored point back along `-normal` against the host piece's own meshes, and seats the item on the face it hits. A miss leaves the item where it was and adds a red "item is off its surface" line to Things to check. Items are never deleted silently.
- **Deleting the piece** deletes the items hung on it, the same rule room fireplaces use now.
- **Transform**: the existing mounted path (`mountTransform`) with the resolved normal, so wall-style mounts, mount points and rotation all behave as they do on walls.
- The existing host types stay exactly as they are. Nothing needs migrating.

## Covered kinds

Building and porch: cabinet runs, built-ins and islands (panels, end panels, counters, shelves), porch fireplaces, porch posts, porch stairs, porch doors, porch sides and railings, interior stairs, chimneys.
Yard structures: pads, retaining walls, fences, pool and spa coping, sheds, fire pits.
Not covered: items on other items (a lamp on a table). That is a separate feature, for later if you want it.

## Who places onto them

The Library drop, drag-move and the gizmo (sliding along the face plane, then reseating) all use one shared `surfaceAt`. Light fixtures and HA devices use the same `surfaceAt`, so they get the new surfaces too. Argyle gains "hang on <piece>", which defaults to the centre of the piece's front face.

## Cost

No added draws or triangles. One raycast per hosted item at build time, against that item's own host meshes only. The bake key carries the resolved transforms, so there is one marker (`+piece-host-1`) and affected rooms rebake once.

## Pieces

1. **Building and porch surfaces.** The piece host itself, plus every building and porch kind listed above, in the editor, Python and Argyle. Once this lands you can hang a TV on a built-in panel, a sconce on a porch fireplace or a lamp on a porch post, and they follow when those pieces are edited.
2. **Yard structures.** Pads, retaining walls, fences, pool and spa coping, sheds and fire pits. Once this lands you can put lights and models on any yard hardscape, and they follow it.

## Tests

- Frame resolver per kind, JS and Python matching on shared fixtures.
- Move, rotate, resize and delete of each host kind (follow, reseat, warning, cascade).
- Edit parity (local patch equals full rebuild), a merge flip mirroring hung items, and the bake key changing when an item moves.
- A demo scene with a TV on a built-in panel and a sconce on a porch fireplace, captured on High and Low.
