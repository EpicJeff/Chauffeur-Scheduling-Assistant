# Sloped yard pads: plan

Design: [2026-12-11-sloped-pads-design.md](2026-12-11-sloped-pads-design.md). Approved 2026-12-11.

Contract (committed first, by the manager): `chauffeur/static/twin/pad_surface.js` (`padSloped`, `padCornerHeight`, `padCornerBlend`, `padEdgeAt`, `padMaxBlend`, `padHeightRange`, `padSurfaceAt`), its mirror `chauffeur/services/twin_pad_surface.py` (`sloped`, `corner_height`, `corner_blend`, `edge_at`, `max_blend`, `height_range`, `surface_at`, `slope_error`), and `chauffeur/tests/test_twin_pad_surface.py`.

## Piece 1: sloped pads

| # | Task | Maker |
|---|---|---|
| 1 | Ground maths and server: `groundAt`/`ground_at` use the pad surface and per-edge blend; consumers of `pad.height` (lawn texture fast path, terrain skirts, wet caps bounds, generator lowest, point snap, pad pick plane, cache keys); `pad_error` + `wall.top` validation; `add_pad`/`update_pad`/clipboard carry `rise_ft`/`blends`; corner insert/delete splices them | Codex |
| 2 | Walls and stairs: `wall.top` stepped (flat at edge high + offset, cap flat); stairs on a sloped edge level at the edge high, top body down to the pad; Python mirrors (porch stairs, wet caps) | Codex |
| 3 | Editor: corner rows (Height absolute, Blend, Up/Down), corner-click focus, Corner heights group over 12 corners, corner labels with heights, pad list range, wall Top select, stair fall note; demo shot of a sloped patio | Gemini |

## Piece 2: elevation points and lines

| # | Task | Maker |
|---|---|---|
| 4 | `site.grade_marks[]` data, validation, ops (`add_grade_mark`, `update_grade_mark`, `delete_grade_mark`), ground maths in JS and Python before pads, lawn texture, cache keys, cap 60 | Codex |
| 5 | Editor: Add elevation point, Draw elevation line, per-point rows, drag, delete, grade tint; demo shot | Gemini |

## Piece 3: reference scene

| # | Task | Maker |
|---|---|---|
| 6 | Invented demo scene recreating a typical grade change (stepped capped wall down a lawn slope, raised pool patio with stairs, lawn falling to a walkout) from existing features; two shots; a gaps report; local range check on the elevation drawing Height | Codex |

Gaps the scene exposes get a short addendum to the design and their own task.

Each task gets an independent review by the other maker. Gate tests per task are named in its brief.
