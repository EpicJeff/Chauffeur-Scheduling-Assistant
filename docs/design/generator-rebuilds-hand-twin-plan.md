# Plan: generator rebuilds the hand-built twin (shell)

Design: `docs/design/generator-rebuilds-hand-twin.md`. One piece.

Household inputs live outside the repo (public): drawings, plot plan, photos and the owner's
export are passed by path only. Key files: the main checkout's `chauffeur/*_api_key.txt`, passed
with `--key-dir`; never printed, never copied.

| # | Task | Maker |
|---|---|---|
| 1 | `tools/twin_live.py build`: full product build in scratch storage, `--record` / `--replay`, budget, house-file output | Codex |
| 2 | `tools/twin_score.py`: feature-by-feature scorer with alignment, scorecard, `--json` | Codex |
| 3 | Baseline: one recorded paid rebuild of the household, first scorecard | EM |
| 4+ | Fix loop: one task per miss family (filed as found), code fixes on replay, prompt fixes with a recorded re-read | Codex |
| 22 | Stacked stairs keep headroom; a porch roof on posts is kept (`services/twin_stairs.py`, `twin_build.py`) | Codex |
| 23 | A garage door goes on the wall where the drawing shows it (`services/twin_garage_wall.py`) | Codex |
| 24 | A storey-and-a-half wing gets one roof from the ground floor eave (`services/twin_wing_roofs.py`) | Codex |
| 25 | Piece 3: facade photo read, sketch and joint solve (`services/twin_facade_photos.py`, read kind `facade_measure`; tests `test_twin_facade_read.py`, `test_twin_facade_photos.py`) | Codex |
| 26 | Piece 3: apply measured storey heights and openings in the draft step (`services/twin_build.py`), record and replay (`tools/twin_live.py`) | Codex |
| last | Capabilities entry, version bump, final review, land | EM + review |

## Task 1: rebuild tool

Files: `chauffeur/tools/twin_live.py` (replace the `build` stub), new test
`chauffeur/tests/test_twin_live_build.py`. Reuse `_local_services`, `_redact`, `PROVIDERS`,
the budget pattern of `record_place`.

CLI: `build --sheets BUILDING_ID=PDF[:pages] ... --plot PDF[:page] --photos IMG... [--photo-building
BUILDING_ID=IMG...] --models claude --key-dir DIR --budget 10 --record DIR | --replay DIR --out HOUSE.json
[--data-dir DIR]`.

Behaviour: create the place (lot + one building per `--sheets`, ids/names/kinds given as
`id[:kind[:name]]`), upload sources, assign page roles the same way the editor does (floor/roof pages:
use the existing `sheet_roles` read when roles are not given, `--roles` override), run
`twin_build.start({'part':'place'}, inline=True)`, and answer every pause the way an owner
accepting the suggestion would (scale, level registration, lot placement), logging each answer.
Record: wrap the reader so every answer is saved as `<record>/<step-key>.json` with usage and model,
before interpretation, redacted. Replay: a reader that serves those files by the same step key and
fails loudly on a missing key (never calls a model). Output: `twin_house_saves.current_document()`
written to `--out`, plus a notes file. Budget: stop before a read whose ceiling would pass it.

Tests (offline, invented data, blank PDFs like `test_twin_build_draft_replay.py`): record with a
stub reader then replay gives the same plan; replay with a missing recording fails naming the key;
pauses are answered; budget stops before the read; scratch storage refuses `chauffeur/data`; keys
never appear in recordings, notes or stdout.

## Task 2: scorer

Files: new `chauffeur/tools/twin_score.py` (pure functions + CLI), new test
`chauffeur/tests/test_twin_score.py`. Inputs: two `.chauffeur-house.json` files (or plan dicts).
Features, match rules and bars exactly as the design table. Alignment: per building matched by
kind then name; best rigid fit (rotation from {0,90,180,270} plus small refinement, translation)
of the L1 outlines; placement scored separately in lot coordinates. Roof surface: sample heights
of every roof plane (top surface, incl. dormers) on a 1 ft grid over the hand roofs' plan area,
using the plan's section data (shared math in `services/twin_roof_derive.py` / roof geometry where
it exists in Python; otherwise a documented plane model per kind). Output: table per building and
feature (precision, recall, F1 or metric, bar, pass) and the five worst misses per feature with
positions; `--json` for machines. Exit 0 always (it is a report).

Tests on invented houses: identical houses score 1.0 everywhere; a moved wall, a missing opening,
a gable vs hip roof, a resplit-but-same roof surface (must still pass), a shifted building
(placement fails, shell passes), a rotated building.


## Task 27: a refused re-read of the rooms never removes a wall (v2.499.1249)

Fault: a rooms wall without doors that was accepted before is lost when a new read of it runs past the
floor edge, also when that read is part of generating again.

Design. Before the rooms merge, `_settle` keeps a copy of the level's live inside walls and the openings.
When `_check_draft_rooms` refuses a read, `_keep_walls_of_refused_reads` puts back what it displaced:

- Walls: only the stretch the refused read lies along, minus what accepted reads cover, with a flag for each part.
- Openings that stood on that stretch come back as they were.
- The refused read stays a ghost with an id of its own and keeps its own openings, flagged as before. No door
  of a refused read is moved to another wall, so `_rooms_fixed_walls` needs no exception.
- A refused ghost deleted beside a live wall leaves a tombstone marked `refused_read`. It cuts the same rooms
  read down to the stretches where a wall stands, and says nothing about that wall.
- Left out by the owner's choice (review 131): openings the refused read takes off a wall that still stands,
  and walls the drawing check moved more than 1 ft from their read. Both are as in the released code.
- `leftover_beside`: a person's edited wall end does not claim the read of the rooms wall beside it.

Tests: `tests/test_twin_build_rooms_hosts.py`. Measured against v2.499.1248 on random invented houses,
with crossing walls; no house may be worse.

## Piece 4: roof pitches from the gable edges (design `-piece4.md`)

The test read showed that marks made on a whole photo are too rough for a gable that is small in it, and that the model
often names the wrong block. So the roof read only finds the gables, a second small read traces each one in an enlarged crop, and
the code decides which roof end a gable belongs to from the camera.

### Task 28: the reads and the measurement
`services/twin_roof_gables.py` (pure): `find_crops`, `trace_edges`, `targets`, `measure`. `twin_reads.py`: `gables` in the
`roof_measure` answer, new kind `gable_trace`. `twin_cost.py` and `tools/twin_live.py` know the new kind. Tests:
`tests/test_twin_roof_gables.py` on invented houses and cameras, additions to `test_twin_reads.py`.

### Task 29: use the pitches in the build
`twin_build.py` runs the trace after the roof read and passes the result to `derive_roof(..., gables=)`; porch and dormer roofs kept from
the draft take theirs directly. Order: hand edits, printed pitch, gable edges, ridge height, estimate. Overlays use the window step's
cameras. Tests: `test_twin_roof_derive.py`, new `test_twin_build_roof_gables.py`. Saved reads without gables give today's result.

### Task 30: one roof over several blocks
A gable whose edges span two blocks counts as evidence for the shared roof, under the existing span rules.

### Task 31: paid check, scorecard, release, review, landing

### Task 32: every roof's own gable gets a close-up read
The first live run marked more gables than one close-up read takes, and the main roof's gable was the one left out. `find_crops` skips photos
without a solved camera, sizes a gable with one visible lower end by both its sides, and takes each roof's own gable first.
Tests: `test_twin_roof_gables.py`, `test_twin_build_roof_gables.py`.
