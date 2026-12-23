# Generator rebuilds the hand-built twin (step 1: the shell)

Status: design, awaiting approval. Build 20261221-113942-chauffeur-cb8ecc.

## Goal

From the household's own drawings, plot plan and photos, the house generator rebuilds the
shell of the twin the owner built by hand: levels, outline, exterior and interior walls,
openings, rooms, roofs and dormers, porches, stairs, and each building's place on the lot.
"Rebuilds" is measured, not judged by eye: a scorer compares the generated house with the
hand-built one feature by feature and the build is done when every shell feature clears its bar.

Out of scope here (roadmap below): cabinet runs, built-ins, fireplaces, porch details
(sides, doors, porch stairs, fireplaces), furnishing, lights and devices, yard planting.

## What exists today

- The live generator is the house editor build: `services/twin_build.py` (steps, merge,
  settle, joints) driving `services/twin_reads.py` (prompts `draft`, `draft_level`,
  `draft_rooms`, `roof_check`, `roof_observe`, `photo_map`, `plot`, `finishes`).
  `services/twin_draft.py` is the older single-call path; it is left alone.
- `tools/twin_live.py` already runs paid reads locally in throwaway storage
  (`CHAUFFEUR_DATA_DIR` outside the checkout), meters every call through `twin_cost`,
  redacts keys and enforces a dollar budget. Its `build` command is a stub.
- The hand-built house (owner export, schema `chauffeur.twin.plan/3`): main house 3 levels,
  197 walls, 67 openings, 45 rooms, 2 stairs, 11 roof sections, 1 dormer, 2 porches; pool
  house 2 levels, 34 walls, 14 openings, 3 roofs, 1 porch. Pieces the owner corrected keep
  the generator's original `read_geometry`, so the export itself shows where reads went wrong.

## Design

### 1. Rebuild locally, for real, in throwaway storage

`tools/twin_live.py build` runs the real product build (`twin_build.start`, the same steps the
editor runs, no pauses) for every building plus the lot, from:
`--sheets` per building, `--plot`, `--photos`, `--key-dir` (the repository's existing
`*_api_key.txt` files; the tool reads them, nothing else does), `--budget` (default $10).

- Every read answer is saved with its usage and model to `--record <folder>` before it is
  interpreted. `--replay <folder>` runs the same build with a reader that answers from those
  recordings: free, deterministic, seconds. Re-reads happen only when a prompt changes.
- Output: the generated house as a `.chauffeur-house.json` (the owner can load it into the
  editor's Houses list to look at it next to their own) and the build's notes.
- Never touches the add-on, the live data, or `chauffeur/data`.

### 2. Score it against the hand-built house

`tools/twin_score.py <generated> <hand-built>` prints a scorecard per building and feature.

- **Placement** is scored on its own (position and rotation on the lot). Shell features are
  then compared in each building's own frame, after a best rigid fit of the L1 outlines, so
  one placement error does not fail every wall.
- Matching is one-to-one with tolerances; each feature reports precision (generated pieces
  that are real), recall (hand pieces found) and F1, plus the worst misses with positions.

| Feature | Match rule | Bar |
|---|---|---|
| Levels | count; elevation and ceiling within 0.25 ft | all match |
| Outline per level | polygon IoU | IoU 0.95 |
| Exterior walls | same line within 0.5 ft, 80% overlap | F1 0.90 |
| Interior walls | same line within 0.75 ft, 70% overlap | F1 0.80 |
| Openings | same wall line, centre within 1 ft, same kind; width within 0.5 ft, sill/head within 0.5 ft | F1 0.85 |
| Rooms | polygon IoU 0.7 on the same level | F1 0.85 |
| Roofs | the roof SURFACE, not its sections: heights sampled on a 1 ft grid over the hand roof's plan area, within 0.5 ft; plus eave and ridge lines | 90% of samples |
| Dormers | centre within 1.5 ft on the same roof face, width within 1 ft | all found |
| Porches | polygon IoU 0.8, floor within 0.25 ft, columns within 1 ft | F1 0.85 |
| Stairs | footprint IoU 0.6, same direction, risers within 1 | all found |
| Placement | position within 1 ft, rotation exact | both buildings |

Roofs are scored by surface because the owner and the generator may split the same roof into
different sections; what must match is the shape you see.

The scorer is generic (any two houses), tested on invented houses. The household's own
drawings, reads and export stay outside the repository (it is public); the household run is
an opt-in check pointed at them by path, the same way `TWIN_OWNER_EXPORT` works today.

### 3. Fix the generator until it scores

Loop: replay, score, take the biggest miss, fix the cause, replay again.
- Fix the code first (parse, merge, settle, joints, roof derivation): free on replay.
- Fix the prompts second (missing feature, wrong reading rule): one paid re-read per change,
  recorded. Expected about $1-3 per full rebuild; I stop and ask at $10.
- Every fix keeps today's hand-made parity and the existing replay and build tests green,
  and gets a test on an invented house that shows the miss and the fix.
- Known gaps to check first: whole-set prompt predates dormers as their own pieces, porch
  stairs, door leaves and window packages; interior walls and rooms come from a separate
  read; the pool house is rotated 270 degrees on the lot.

## Pieces

One piece. The rebuild tool and the scorer on their own change nothing the owner can use;
the piece lands when the generator clears the bars (or, if a bar proves out of reach from these
drawings, with the scorecard and the reason, agreed with the owner before landing).

## Round 2 (reopened 2026-12-22)

v2.499.1195 landed before the bars cleared. This round carries on under the same goal and landing rule. Order:
diagnose every miss (read / code / scorer / answer key), free code fixes (main house interior walls, openings, rooms,
heights, roof, dormer, porches; then pool house rooms, porch, openings, placement), the smallest set of paid re-reads
(main-house-draft-2 for the upper stair, plus its downstream reads), then a final paid rebuild and scorecard.
The read cap is $40 in total for the build, replacing the $10/$20 stops. A bar that proves out of reach is agreed with the owner, with evidence, before landing.

Owner decisions, 2026-12-22:
- Reviewed work may land as a piece at any time; the build carries on to every bar afterwards.
- Every fix must be generic (work for anyone's house), never a per-house note. Use the current drawings and photos fully
  (survey precedence, photo metrology from known sizes) before asking for more photos.
- The site survey is the placement truth: placement is judged against the survey body, not the hand-built twin.

Piece 1 (v2.499.1198): the floor tiles, stair detail read and rooms publication. The pool house passes every bar its
drawings decide; its porch is drawn shallower than built. Piece 2: as-built techniques (survey precedence for porches and
footprints, photo metrology for porch depth and posts, placement scored against the survey) and the main-house interior
(dimension-string read). Piece 2 in detail: `docs/design/generator-rebuilds-hand-twin-piece2.md`.

## Cost

No runtime cost: nothing changes in the viewer, editor rendering or bake. Read spend is
development only, metered and capped as above. The generator's own output is ordinary twin
pieces, so a generated house costs what the same hand-built house costs.

## Roadmap after the shell (later builds)

1. Interiors from the floor plans: cabinet runs, islands, bath fixtures and built-ins read as
   today's run format (the older `twin_draft` counter fixtures are retired), scored the same way.
2. Fireplaces, chimneys and porch details (sides, doors, porch stairs, porch fireplaces).
3. Lights, switches and devices from electrical sheets, matched to Home Assistant areas.
4. Finishes and materials from photos, scored against the owner's chosen materials.
5. The yard from the plot plan and photos: hardscape, pool, fences, grade.
