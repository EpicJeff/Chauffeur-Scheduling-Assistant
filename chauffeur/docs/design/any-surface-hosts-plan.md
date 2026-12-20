# Plan: any house surface hosts items

Design: `any-surface-hosts.md` (approved 2026-12-19).

| Task | Maker | What |
|---|---|---|
| 70 | Codex | Piece host core: host shape, `pieceFrame` JS + Python for building and porch kinds, point, normal and mounted transform, validation, follow, reseat and off-surface check, delete cascade, merge flip, edit parity, bake marker `+piece-host-1` |
| 71 | Codex | Editor and Argyle: `surfaceAt` for every piece pick (render-mesh hit, not pick proxies), Library drop, drag re-host, gizmo slide-on-face, fixtures and devices, Argyle "hang on piece", demo scene (TV on built-in panel, sconce on porch fireplace) |
| 72 | Manager | Claude review of 70+71, shots High/Low, version bump + caps line, land piece 1 |
| 73 | Codex | Yard kinds: pads, retaining walls, fences, pool/spa coping, sheds, fire pits (frames, picks, Argyle, tests) |
| 74 | Manager | Review, shots, bump, final land |

## Host contract

`host: {piece: {kind, id, porch?}, at: [x, y, z], normal: [x, y, z]}`, all in feet in the piece frame.

`pieceFrame(building, ref) -> {origin: [x, y, z], yaw_deg, level} | null` gives the building-local origin and the rotation about up, matching what the generator uses to place that piece. World point = origin + R(yaw)·at. Normal = R(yaw)·normal, then `offset` along it.

Kinds in piece 1: `run` (covers cabinets, built-ins and islands), `porch_fireplace`, `porch_post`, `porch_stair`, `porch_door`, `porch_side`, `stair`, `chimney`.

## Tests

The `tests/` files are named in each task's brief, one by one.
