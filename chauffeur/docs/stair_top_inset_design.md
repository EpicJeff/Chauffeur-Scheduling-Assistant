# Stairs keep the outline they come off

Bug fix. Stairs off a yard pad edge or a porch side push the top surface outwards: the flight's first block is a full tread at the top height, built **outside** the edge, so the pad or porch reads one tread (11 in by default) deeper along that edge, plus a 1 in tread nose past each end.

## The rule

A stair never changes the outline of the thing it comes off. The top surface is the top step; the flight starts one riser down, right at the edge.

## Geometry (`stairFlight`, shared by pads and porches)

- **Same risers, one tread less.** The riser count is unchanged (`ceil(drop / riser)`, equal rises). Today block `i` (0..count-1) has its top at `top0 - i·riser` and sits at `v ∈ [i·tread, (i+1)·tread]` outside the edge. After: blocks `i = 1..count-1` only, each moved in by one tread, so the first block below the surface starts at the edge (`v = 0`). Run = `(count - 1) · tread`. The pad or porch face is the first riser.
- **Top tread set into the surface.** When treads are on, the top tread is a slab inside the outline, `v ∈ [-tread, 0]`, the full stair width and no wider, front edge flush with the edge (no nose past the outline), top 1/4 in proud of the surface so it reads flush at any distance without shimmering against the lawn or slab. It takes the tread material. It joins the flat tops (`emitTop`) and the grass covers clear it like any pad-edge solid.
  - On a porch with no tread material of its own, the tread already shares the slab's finish, so no top piece is drawn: the floor is the top step.
  - Treads off (plain blocks): no top piece.
- **Lower treads keep their nose** over the riser below, as now; nothing changes below the top step.
- **One riser only** (drop ≤ one riser): no blocks outside the edge at all; the top tread, when on, still marks the stair.
- **Rails** start on the first step below the edge and follow the flight down as now; no post stands outside the edge on a missing block.
- **Stair top lift** (`above_in` / Auto meeting a patio or pavers) is unchanged: `top0` is still the lifted top, and the first block is one riser under it.

## Everything that mirrors the run

All of these drop the run by one tread so the footprint, overlap checks and wet looks match the new flight:

- `porch_stairs.js` `porchStairFootprint` and `services/twin_porch_stairs.py` (overlap errors between porch stairs);
- `sky/wet_caps.js` (wet stair tops);
- grass covers in `yard_grass.js` follow automatically (they project the emitted geometry).

## Data and rebake

No data change, no migration. Existing stairs get one block shorter on the next build; the bake goes stale once (one rebake).

## Cost

Fewer draws' worth of triangles: one box (12 tris) fewer per flight, plus one tread box where the inset top tread is drawn. No new materials, samplers or shader variants.

## Checks

- Node tests: block count, run, first block at `v = 0`, inset tread inside the outline, nothing emitted at `v < -tread` or past the stair's ends at the top, porch with no tread slot draws no top piece, one-riser case.
- Python test for the porch footprint mirror.
- Screenshots before/after: a raised lawn pad with a stair edge and a porch with side stairs, in the default overview, the pad focus and a close-up.

## Pieces

One piece: the fix lands whole.
