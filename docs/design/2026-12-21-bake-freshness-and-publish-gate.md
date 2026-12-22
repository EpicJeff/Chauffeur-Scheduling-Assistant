# Bake freshness and the Publish gate

Two owner bugs, one cause family: the editor strip, the bake runner, Publish and the viewer each decide "is this lighting baked?" with their own rule, and the rules disagree.

1. **Stuck "out of date: 1 light".** The strip (`bake/runtime.js editorFreshness`) needs more evidence for a light to count as current than the runner does (`bake/baker.js isStale`). The strip also checks the model-occluder hash, the cheap stamp, page presence/integrity and the real-time record; the runner checks key, location, channel, scale, pages and the grid. A light that passes the runner's test and fails the strip's is never re-baked: the queued job starts, finds nothing to do, and the strip says stale again.
2. **Viewer shows every light live.** Publish has a shortcut (`editor/status_chip.js`, `services/twin_publish.py`): when the draft's lighting fingerprint matches the published round's, it publishes with no bake check and carries the old bake key forward. The viewer ignores that stored key and reads the bake at the atlas key it computes from the current geometry and bake code. Geometry edits, or bake-code changes that move the key, publish a house with no bake where the viewer looks. Every light then goes live and nothing says so.

## Fix

**A. One freshness rule.** Move the per-light "current or stale, and why" test into `bake/freshness.js` as one function. The strip and the runner both call it, so a light the strip calls stale is a light the runner re-bakes. It returns a reason (`model shadows changed`, `page missing`, `page damaged`, `never baked`, `scale missing`, `re-bake pending`, `grid out of date`).
- The job first reproduces the stuck light in a node test (every light kind: room lamp, yard, object/absolute lamp, emitter group, irradiance-scaled sum) and names which check splits the two rules. That check is the root cause and gets its own regression test.
- The Hub's scale-0 lead is ruled out on reading: a rendered scale is never below 1e-6, so it is above 0. The test still covers a grid-only re-bake that keeps an unset scale.

**B. The strip names the light.** "Lighting out of date: 1 light" becomes "Lighting out of date: Fire pit (model shadows changed)" for one or two lights, and "3 lights" with the names in a tooltip beyond that. Next time anything sticks, the strip says what and why.

**C. Publish needs a complete bake at the viewer's key.** Matches the published-runner design: Publish bakes first, then swaps.
- Editor: drop the same-fingerprint shortcut. If the draft has a complete manifest at its current atlas key, publish at once. If not, bake (PC runner or this tab) and swap when complete, as the existing pending path already does.
- Server: `publish()` always needs a key, and a complete manifest at that key whose lighting matches the round. The carry-forward branch goes. A publish with no key gets a 409 "Bake this house before publishing."

**D. The viewer says when it has no bake.** When the published house has no manifest at the viewer's key, parents see "This house has no baked lighting yet. Bake and publish in the house editor." with the editor link. Wall panels and non-parents see no change, live lighting as now. A console line names the key it looked for.

## After it lands

The current published house has no bake at its key. One Publish from the editor fixes it: under the new gate it bakes on the PC and then swaps. A needs-you note gives the steps.

## Checks

- Node tests: freshness agreement per light kind, the named root cause, the strip label, the publish gate in the chip.
- Python: `twin_publish` tests for the removed shortcut (no key = 409; complete manifest = publish; incomplete = 409).
- Browser: editor on PC High, bake to completion, strip reads up to date; Publish, then the default viewer overview, a building focus and a close-up show baked lighting. Demo house only in pictures.

## Pieces

One piece: each part alone leaves a bug the owner can still hit.
