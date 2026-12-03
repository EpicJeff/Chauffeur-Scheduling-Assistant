# Plan: width per point on paths

Design: `docs/superpowers/specs/2026-12-03-path-width-per-point-design.md`.

## Contract (both tasks build on it)
- Path fields: `widths?: (number|null)[]` (same length as `points`, each null or 1..30 ft), `width_blend?: 'smooth'|'straight'` (default smooth).
- `path_shapes.js` exports:
  - `pathWidthAt(path)` → `{ stations: number[], widthAt(s): number }`, where s is distance along `pathCentreline(path)` and stations are the drawn points' distances.
  - `pathCentreline(path)` is unchanged.
  - `pathSamples(path)` → `[{ at:[x,y], s, half }]` per centre-line sample.
  - `pathBoundaries(path, extra = 0)`: the offset is `half(s) + extra`. The old second argument (an absolute half width) is replaced by `extra`, and every caller is updated.
  - `pathHasWidths(path)`, true when any width entry is non-null and differs from `width`.
  - `pathWidthsAfterEdit(path, nextPoints, handle)`: widths for an inserted or removed point (used by the editor).

## Task 1: geometry and server (Codex)
- **Files:**
  - `static/twin/path_shapes.js`
  - `static/twin/paver_layout.js` (varying strip half; rows from the max width; whole drops, cut clips; the estimate uses the mean width)
  - `static/twin/twin_yard.js` and `static/twin/yard_grass.js` (curb uses `extra = .5`)
  - `static/twin/pad_edge_geometry.js` (max half)
  - `services/twin_fixtures.py` (`_path_outline` mirror)
  - `services/twin_site_shapes.py` (create, update and validate accept `widths` and `width_blend`; length and range checks; per-point lot radius; mean-width estimate)
- **Tests:**
  - `test_twin_site_drawing_js.py`, `test_twin_paver_layout_js.py`, `test_twin_yard_grass_js.py`, `test_twin_paver_yard_js.py`
  - `test_twin_site_shapes.py`, `test_twin_fixtures.py`
  - A constant path stays byte-identical. Smooth and Straight flares are covered, plus rounded and smooth stations.

## Task 2: editor and Argyle (Gemini)
- **Side handles:** a `path_width` handle on each point at ±half along the point normal. Dragging sets `widths[i]`, snapped to the inch and clamped to 1..30.
- **Inserting and removing points:** insert and remove go through `pathWidthsAfterEdit`.
- **Properties:** a **Width change** choice, the **Point widths** list (a blank row is null) and **Reset widths** (`widths: null`), in both `site_shape_shelf.js` and `selection_fields.js`.
- **Scale and copy:**
  - `group_transform.js` and Size % scale the widths.
  - `clipboard.js` copies `widths` and `width_blend`.
- **Argyle:** the agent op text in `agent_tools_v2.py` names `widths` and `width_blend`.
- **Tests:** the editor JS tests named in the brief, then a browser look at a driveway apron and a paver path narrowing, in the default overview and up close.

## Landing
- Run `bump_version.py`, add a `system_capabilities.md` entry, then hand off to the final review.
