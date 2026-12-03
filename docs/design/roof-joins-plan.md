# Plan: roof joins, pieces 1 and 2 (build ad6eae)

Design: `docs/design/roof-joins.md` (approved 2026-12-03). Pieces 3 and 4 are
filed as ideas for their own builds.

## Task 1: owner-house capture tool and before captures (Gemini)

`chauffeur/tools/house_capture.py`: loads a `.chauffeur-house.json` export
into a scratch data dir (never live data), serves the app, opens the twin
viewer in installed Chrome (Playwright, channel `chrome`), waits for shaders to
settle (program count unchanged 60 s on High), and writes PNGs for named views,
plus a JSON of draws, triangles and programs. Views: default overview; pool
house focus; patio join close-up from outside; patio join from under the
patio; main house front porch roofs; main house garage/upper-gable valley;
Office east wall (piece 3 reference). Output to `shots/<label>/` (ignored).
Before captures are taken on the unchanged code.

## Task 2: roof solid trim, piece 1 (Codex)

`chauffeur/static/twin/twin_roof.js`: roofs trim as solids. For sections of
different roofs, A keeps a point of its slab where `A_top >= B_top`, or where
`A_top <= B_top - t_B` and the point is outside B's walled interior. Otherwise
it's removed. Linear per face pair, so the existing `clip` and `subtract` are
enough. Supported sections are trimmed by walled ones, never the reverse. This
replaces `retainLower` keeping hidden pieces inside the walls.
`twin_generator.js`: walled and supported groups use the trimmed meshes. There
is no thickness band on an edge lying on another roof's top (the valley).
Fascia, soffit and underside follow the trimmed top. Gutters
(`gutters.js` / `sky/eave_streams.js`) stop where an eave is trimmed.
Tests in `chauffeur/tests/test_twin_roof_joins_js.py`.

## Task 3: high edge joins, piece 2 (Codex)

`twin_roof.js joinedSections(sections)`: a shed section's high edge within
3 ft in plan of another roof extends up its slope to meet that roof's top
(capped at 6 ft); Task 2's trim cuts the excess. Applied once wherever
sections feed roof geometry (generator, gutters, eave streams). Supported
roofs keep their authored area for undersides, ends and supports; only the
slab extends. Rotated `roof_frame` roofs work in their local frame.
Tests in the same file.

## Task 4: proof, cost and landing (Claude, me)

After captures with the same tool, side-by-sides for the owner, cost numbers
(draws, triangles, programs, buildTwin time), capabilities entry, version
bump, final review by a maker other than the implementer, ready, land.
