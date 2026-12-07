# Plan: stairs keep the outline they come off

Design: `docs/stair_top_inset_design.md` (approved 2026-12-07). One piece.

## Task 1 (Codex): flight starts at the edge, top tread inset

Files:
- `static/twin/pad_edge_geometry.js` `stairFlight`: blocks `i = 1..count-1` at `v ∈ [(i-1)·tread, i·tread]` (treads keep their nose, `+nose` in v, `length + 2·nose` wide); run = `(count-1)·tread`; footing sampled over the new run (at least the edge line when run is 0). Inset top tread when treads are on: box `length` wide, `tread` deep at `v ∈ [-tread, 0]`, top at `top0 + 1/4 in`, thickness 1.5 in, part `'tread'`, same role/slot as other treads; `emitTop` gets its rectangle at that top. New option so porches can skip it: `stairFlight(plan, frame, top0, stair, emit, emitTop, low0, {topTread = true} = {})`.
- `static/twin/twin_generator.js` porch call: pass `{topTread: !!stair.materials?.tread}`.
- Rails: posts at `v = inset` start on the first block below (`top0 - riser`), end as now on the bottom block; skip the rail when `count === 1`.
- `static/twin/porch_stairs.js` `porchStairFootprint` and `services/twin_porch_stairs.py`: run = `(count-1)·tread`.
- `static/twin/sky/wet_caps.js` (~line 112): stair source covers the inset tread and the shortened run: span `v ∈ [-tread, (count-1)·tread + nose]`.

Tests first:
- `tests/test_twin_porch_stair_geometry_js.py`: new cases for block count/positions, nothing outside the edge at `top0`, inset tread inside the outline and within `[0, length]` along the edge, porch without a tread slot draws no top piece, one-riser case, rail start. Update the pinned digests only after the new geometry checks pass, and say so in the report.
- `tests/test_twin_porch_corners_ops.py` / porch stair ops tests for the footprint mirror (JS and Python agree).
- Named neighbours: `test_twin_stair_top_js.py`, `test_twin_wet_receivers_js.py`, `test_twin_lazy_caps_js.py`, `test_twin_yard_material_slots_js.py`, `test_twin_porch_stairs_ops.py`, `test_twin_yard_grass_js.py`.

## Then (manager)
Gemini review, before/after shots (`twin-pad-edge-focus`, `twin-porch-stairs`, plus default overview and close-up), version bump, capabilities entry, land.
