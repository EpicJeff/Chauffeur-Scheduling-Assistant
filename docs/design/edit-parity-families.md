# Edit parity for the other part families

Follows edit parity v2.499.1039 / .1041 (`docs/superpowers/specs/2026-12-03-edit-parity-design.md`).
Same rule throughout: **a patched result equals a cold generate of the same plan**, proven by the
Node corpus (`tests/test_twin_edit_parity_js.py`) and `view.verifyParity()`.

## Where we are (corpus baseline, main 738de085)

86/86 cases match a cold build. These still regenerate their whole building on settle
(other buildings are already reused):

| Family | Cases that rebuild today |
|---|---|
| Porches and posts | add/delete post, every screened post edit, cancelled post drag, add/update/delete porch stair, porch `porch_beam`, roof `gable_ends`, room kind to porch |
| Openings and objects | gable-hosted opening resize/move, hosted object scale/rotate (`set_object`), multi-joint `move_joints` |
| Roofs and gutters | any explicit roof edit (pitch, overhang, ends, kind, add/remove section); gutter changes outside the edited roofs |
| Stairs and site | wall/joint/room edits on storeys a stair cuts or heads into, auto-terrace joint moves, site edits alongside a structure patch, building base changes |

Wall release on the large fixture house: about 1.9 s main-thread work, longest task 1.06 s
(local patch ~250 ms, server-answer patch ~500 ms, yard exposure ~520 ms).

## Approach

Every family uses the same machinery as walls: an explicit **scope** (owners to regenerate,
read context from both plans), the cold generator emitting only those owners, ranges swapped in
place, exact cover and exposure for replaced owners only. Fallback stays as the safety net, with
a named reason, for anything outside a proven scope.

- **Porch scope.** One porch owner = slab, posts, footings, screens, steps, its roof or awning,
  beams/aprons, closed ends and their supplying wall, gutters on that roof, cover. Porch ops and
  porch-detail saves route to a porch-scoped structure patch instead of a building rebuild.
- **Roof scope.** Edited sections close over joins, tucks and lower roofs they touch; walls and
  gable fills under them (wall tops), ceilings below, openings in gable fills, solar, gutters and
  spouts on those roofs, cover. Gable-hosted openings patch their wall plus the roof fill owner,
  and track live during a drag.
- **Stairwell scope.** Instead of falling back, a structure edit on a cut/head storey adds the
  stair's ceiling, soffit and cut-edge owners and the full slabs of those storeys.
- **Site scope.** A site edit regenerates only the yard parts it touches and re-bases only the
  buildings whose ground actually changes.
- **Release speed.** Skip the answer patch when the server answer renders the same as the local
  plan (compare render keys, not provenance); when it differs, patch only the owners that differ
  from the local result, not the whole release closure. Slice yard exposure into frame-budgeted
  chunks (~8 ms) so it never blocks input. Profile the local patch and cut repeated cold context.
- **Edit queue gaps.** `isGestureActive` covers fixture, terrain and library drags; history
  `perform` lanes settle once; lot ops go through the edit queue; room bounds in structure scope pad
  by half wall thickness; capabilities doc corrected (gable openings, drop the 52-case count).

Out of scope: adding/removing levels and editing stairs themselves still regenerate the building.

## Pieces (each lands on its own)

1. **Wall moves stop freezing.** Release speed + edit queue gaps. Target on the fixture house:
   under 600 ms total main-thread work, no task over 200 ms. The owner can drag walls on the real
   house without the hitch, and fixture, terrain and library drags no longer fight the settle.
2. **Porch editing is instant.** Porch scope: posts, screens, stairs, beams, gable ends, room kind.
   The owner can add, remove and resize posts and steps and switch beams/ends without a rebuild.
3. **Roofs, gable windows and objects patch.** Roof scope, gable openings (live during drag),
   object scale/rotate, multi-joint moves. Roof tuning becomes interactive on the real house.
4. **Stairwells and site edits patch.** Stairwell scope, auto-terrace joints, site scope. No
   ordinary edit regenerates a building any more.

## Proof and cost

Each piece: new corpus cases asserting `patch` (not `rebuild`) with cold parity, `PARITY_PROVEN`
kept equal to the observed set, the live Chrome check on fixture and demo houses, and longest
task / total busy per op reported before and after. No new draws, programs, samplers or bake
version: patches only change when work happens, not what is drawn.
