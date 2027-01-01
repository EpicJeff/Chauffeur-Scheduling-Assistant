# Plan: double-booked question, then Mind suggestions you can trust

Design: `double-booked.md`, approved 2027-01-01. Paths are under `chauffeur/`. Every task writes its tests first.

## Piece 1: the double-booked question

1. **Contract** (Claude). `services/double_booking.py` signatures, `Event.not_going`, `tests/test_double_booking.py`.
2. **Server** (Codex). Fill in the contract; choice table in `services/storage.py`; refresh and day hash in `main.py`; routes `POST /api/double-bookings/{key}/choose` and `/undo`; finding kind `double_booked` and no false alert in `services/watchers.py`; options in `services/situations.py`; chat proposal action and Argyle tool.
3. **Screens** (Codex). One shared builder `static/double_booking.js`, used by the event window on phone, calendar and dashboard; "Not going" badge in the timeline; demo data and a named demo shot.
4. **Land** (Claude). Browser check on phone and dashboard, refresh time before and after, capabilities entry, version, independent review, land the piece.

## Piece 2: a Mind you can trust to tap

5. **Contract** (Claude). `services/action_effects.py`: `describe(action_type, targets) -> {'label', 'effect'}`, no schedule assumption (agreed with build 2f0551), with tests.
6. **Real drivers, and dismissals that last** (Codex). Who can drive in the Mind's snapshot and planner, a code check on drive moves, series key on insights.
7. **Buttons that say what they do** (Codex). Typed moves from the Mind; labels and effect lines on Mind cards, schedule alerts and chat proposal cards; a changed kind of action never runs under the old label.
8. **Land** (Claude). Browser check, capabilities entry, version, independent review, final landing. The landing summary names all five hub items.
