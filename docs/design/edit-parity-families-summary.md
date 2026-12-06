# Edit parity for the other families: approval summary

Full design: `docs/design/edit-parity-families.md`.

**Rule unchanged:** a patched result equals a cold build, proven by the corpus and `verifyParity()`.

**Today (corpus, 86/86 match cold):** these still regenerate their building: porch post add/delete,
screened posts, porch stairs, porch beam and gable-end saves, room kind to porch; gable-window
edits; object scale/rotate; multi-joint moves; every explicit roof edit; edits near stairwells;
auto-terrace joints; site edits next to a structure patch. Wall release on the large fixture house
still does ~1.9 s of work (longest task 1.06 s).

**Approach:** the same scoped cold patch as walls, with new scopes for porches, roofs (joins, tucks,
wall tops, ceilings, gable fills, gutters, solar, cover), stairwells and site. Fallback stays as the
named safety net.

**Pieces, in order, each lands on its own:**
1. **Wall moves stop freezing.** Skip the server-answer patch when it renders the same as the local
   result, otherwise patch only the owners that differ; slice yard exposure across frames; trim the
   local patch. Plus the edit-queue gaps (fixture/terrain/library drags, double settles, lot ops,
   room bounds pad, capabilities fixes). Target on the fixture house: under 600 ms total, no task
   over 200 ms.
2. **Porch editing is instant.** Posts, screens, steps, beams, gable ends, room kind patch the porch.
3. **Roofs, gable windows and objects patch.** Roof tuning is interactive; gable windows follow the
   drag live.
4. **Stairwells and site edits patch.** No ordinary edit regenerates a building.

**Out of scope:** adding/removing levels and editing stairs themselves still regenerate the building.

**Cost:** no new draws, programs, samplers or rebake. Each piece reports longest task and total
busy per edit, before and after, on the fixture and demo houses.

**Split:** Codex implements every task (Gemini is out until Dec 8); I write the scope contracts
and tests first and review, with Gemini taking reviews once it is back.
