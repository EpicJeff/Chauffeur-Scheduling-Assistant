# Lighter models: plan for the first half of the Models piece

Design: `2026-12-23-twin-baked-tier.md`, section "Models piece" (approved 2026-12-24). The piece has a natural break point, so it lands in two steps:

1. **Reducer settings per model (this plan).** The owner makes a heavy model light in the Library, chooses how, and sees the result. Low gets faster at once.
2. **One baked mesh per model at publish**, with texture resolution per model and per copy, and "Keep original materials". Planned separately after step 1 lands.

## What the trial showed

The method below was tried on household models at a goal of 5%, with a drift of 1% of the model's size. Triangles before and after:

| Model | Today's lightest | Merge first | Crude |
|---|---|---|---|
| Pool equipment | 143k | 86k | 15k |
| Outdoor kitchen | 122k | 93k | 8k |
| Shower | 48k | 18k | 2k |
| Kitchen unit | 69k | 35k | 5k |
| Car | 370k | 223k | 51k |

The trial started from the stored Mid level and also removed doubled faces. Crude at 1% looks right at overview distance. At 2% it shows damage close up. Two rules came out of the trial: one error limit shared by the whole model, and simple pieces kept exact.

## Record

`lod_reduce` on a model record: a list of three rows, Full, Mid, Far.

`{"method": "careful" | "merge" | "crude", "drift": 1, "doubled": false}`

- `drift` is a percentage from 0.1 to 10.
- A missing list, or a row equal to `{"careful", 1, false}`, means today's behaviour. Reads add the default; legacy records are not rewritten.
- It is editable, takes part in undo, redo and reset, and is refused for built-in models, like `lod_percent`.
- Changing a row drops that level's file and rebuilds it, like a percentage change.
- Each `lods` entry records the `reduce` it was made with. An upload whose `reduce` differs from the record is a conflict. A missing one means the default.
- `occluderInputs` adds the Mid row only when it is not the default, so untouched models keep their bake keys byte for byte.

## Reducer

**Careful** is today's code. At the default its output is identical. Another drift sets its error limit.

**Merge first** and **Crude**:

1. Bring every visible mesh into the model's own space, flipping the winding under mirrored transforms, and join meshes that share a part. Parts are never joined to each other, so part materials, glow and glass keep working.
2. Weld by position at 1/10000 of the model's largest side. Drop collapsed faces and exact duplicates with the same winding. With `doubled` on, also drop opposite-winding duplicates and make that part double sided.
3. Split into connected pieces. A piece of 64 triangles or fewer whose span is over four times the current error stays exact.
4. Reduce the rest with one error for the whole model: `simplify` with `Prune` for Merge first, `simplifySloppy` for Crude. The error passed for a part is `error * model size / part size`. Bisect (7 steps) for the smallest error whose total meets the goal, never above `drift`. If the goal is not reached at `drift`, keep that result.
5. A part that comes back empty is retried at half the error, up to 8 times, then kept welded. A part never disappears.
6. Each output corner takes normal, UV and colour from the source vertex at that position whose normal is nearest the new face's normal. If that is more than 60 degrees off, it takes the face normal.

It runs in the existing worker, with the same cancel, timeout and oversized-model behaviour.

## Library page

In "Detail levels", each level gets, beside its percentage: a method, a drift, and "Remove doubled faces". A "Compare" view shows Full beside the chosen level, turning together, at two distances: close, and the distance where that level is used. Triangle counts show on both sides. When the goal was not reached, the page says so and suggests the next step.

## Tasks

| Id | Task | Maker |
|---|---|---|
| 18 | Reducer, record, upload, rebuild and bake key | Codex |
| 19 | Library controls and compare view | Codex |
| 20 | Check on real models, version, review, land as a piece | Claude |

## Checks

- Unit tests for each reducer rule on made-up shapes; untouched models give identical bytes and bake keys.
- Household models, checked privately: triangles per method, and pictures close up and at overview distance.
- Low's draws and triangles before and after on a demo house.
