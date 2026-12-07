# Plan: turning a mode off keeps its devices

Design: twin-modes-keep-devices.md (approved 2026-12-07).

## Task 1 (Codex): markers ignore the mode strip
- `chauffeur/static/twin/live/live.js` `draw()`: `shown` filters by navigation/level only; drop the `modeForeground` import.
- `chauffeur/static/twin/live/modes.js`: delete `modeForeground`; keep each mode's `foreground` rule.
- Tests: `test_twin_modes_js.py` sweep asserts the lamp marker always visible, plus a new all-modes-off check (every kind drawn, light tap calls HA);
  `test_twin_security_js.py` light marker visible in Security solo; `test_house_twin_live_rooms.py` lock marker visible in Lights solo.
- Gate: those files plus `test_twin_climate_js.py`, `test_twin_energy_js.py`, `test_twin_live_rooms_js.py`, `test_house_twin_live_markers.py`.

Review: Gemini. Landing: version bump and a `system_capabilities.md` entry before the final review.
