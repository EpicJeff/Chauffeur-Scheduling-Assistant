# Generator rebuilds the hand-built twin: the shell (summary)

Full design: `docs/design/generator-rebuilds-hand-twin.md`.

**Goal.** From your drawings, plot plan and photos, the generator rebuilds the shell of the twin you built by hand: levels, outline, walls, openings, rooms, roofs and dormers, porches, stairs, and where each building sits on the lot. Measured, not judged by eye.

**1. Rebuild locally.** `tools/twin_live.py build` runs the real editor build (same steps, no pauses) in throwaway storage, with the repo's existing API key files and a $10 budget. Every read is recorded; replaying the recording is free and takes seconds, so paid re-reads happen only when a prompt changes. Output is a house file you can load into the editor's Houses list to look at beside yours. Your house in the add-on is never touched.

**2. Score it.** `tools/twin_score.py` compares the generated house with yours, feature by feature, after lining up each building, with placement scored separately. Bars:
- Levels all match (elevation, ceiling within 0.25 ft); outline IoU 0.95
- Exterior walls F1 0.90, interior walls F1 0.80
- Openings F1 0.85 (kind, centre within 1 ft, size within 0.5 ft)
- Rooms F1 0.85; porches F1 0.85; every stair and dormer found
- Roofs by the surface you see, not by how sections are split: 90% of samples within 0.5 ft
- Placement within 1 ft, rotation exact

Your drawings, reads and house file stay outside the repository (it is public); the scorer's own tests use invented houses.

**3. Fix until it scores.** Replay, score, fix the biggest miss, repeat. Code fixes first (free), prompt fixes second (one paid re-read each, about $1-3; I stop and ask at $10). Every fix keeps existing build and parity tests green.

**Pieces.** One. The tool and scorer alone give you nothing to use; it lands when the bars clear, or, if a bar is out of reach from these drawings, with the scorecard and the reason, agreed with you first.

**Cost.** Nothing changes in the viewer, editor or bake.

**Roadmap after this:** interiors (runs, islands, baths, built-ins), fireplaces and porch details, lights and devices from electrical sheets, finishes from photos, the yard from the plot plan.
