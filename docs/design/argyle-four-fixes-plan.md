# Argyle four fixes: plan

Design: `docs/design/argyle-four-fixes.md` (approved 2026-12-10). One piece per fix, landed in order. Implementers never commit or bump; the manager bumps (`tools/bump_version.py`) and adds the `system_capabilities.md` entry before each piece's final review.

## Piece 1: scroll vs dismiss (task 1 Codex, task 2 manager)
- `chauffeur/static/pwa_home.js`: one helper, e.g. `swipeStart(e)` returns `{x, y, scroller, top}` where `scroller` is the nearest ancestor of `e.target` (up to and including the home root) whose computed `overflow-y` is auto/scroll and `scrollHeight > clientHeight + 1`; `downDismissAllowed(start)` is true only if `!start.scroller` or (`start.top <= 0` and `scroller.scrollTop <= 0` at end). Use it in the greeting carousel, answer card and `.ah-sheet` touch handlers for the downward branch only.
- Tests first in `chauffeur/tests/test_pwa_home.py` (node + fake DOM harness): tall card scrolled to 120, swipe down -> not dismissed; scrolled 0 then swipe down -> dismissed; swipe that started at 120 and ended at 0 -> not dismissed; sideways runner-up unchanged; sheet the same.
- Neighbours: `tests/test_pwa_cards_mount.py`, `tests/test_pwa_built_card.py`.

## Piece 2: orb in dark (task 3 Gemini, task 4 manager)
- `chauffeur/static/argyle_orb.js`: `uDark` target from `document.documentElement.classList.contains('dark')`, observed with one MutationObserver on `class`; eased per entry over about 300 ms; no DOM reads in the frame loop. Retune the dark branch of the shader only (light output at uDark = 0 must stay pixel-identical within 1/255).
- `chauffeur/static/argyle_orb.css`: `html.dark` variants: no ring box-shadow, soft violet glow, white glyph at higher opacity, `argyle_orb_still_dark.png`. Same for `.ah-more-orb-tile` in `pwa_shell.css`.
- New `chauffeur/static/argyle_orb_still_dark.png` rendered from the shader at uDark = 1, idle, same size and framing as the light still.
- Tests: `chauffeur/tests/test_argyle_orb.py` (theme switch sets the uniform target, light value 0, dark 1; dark still referenced under html.dark). Before/after shots dark and light: panel orb, phone tab bar orb, Argyle home idle/listening/thinking.

## Piece 3: navigate to an event (task 5 Codex, task 6 manager)
- `chauffeur/services/phone_actions.py`: normalised title match (casefold, punctuation and hyphens to spaces, joined/split words compared with spaces removed, filler words dropped: the, a, my, event, calendar, on, today, tonight, at, to); token-subset match either way; ordering as `_event_order` but today's occurrences first. Two locations -> same "look it up" error. A non-address target with no event match: if the target looks like an event (shares a meaningful word with any upcoming event title) return the "look it up" error; else route with the household's town appended (from the home address setting) when one is set.
- Tests first: `chauffeur/tests/test_phone_actions.py` (or the existing phone handoff test file): hyphen/joined-word/filler variants resolve to the event; two places still refuse; bare store name gets the town; address unchanged.
- `chauffeur/tools/argyle_live_asks.json`: two loose-wording navigate asks.

## Piece 4: waiting on return (task 7 Codex, task 8 manager)
- `chauffeur/main.py`: `LAST_WAITING_TIME`; `/api/stream` yields `data: waiting` when it moves. Bumped where a board's `search_finished_at` is set and where a mission sets its ask.
- `chauffeur/templates/app.html`: stream `waiting`, `visibilitychange` visible and `pageshow` persisted call `window.PwaHome?.recheckWaiting?.()` plus the situations refresh.
- `chauffeur/static/pwa_home.js`: `recheckWaiting()` coalesced (one in flight, min 10 s apart unless forced by `waiting`), calls `loadKeptCards(true)`; redraws only at rest (greeting mode, no sheet, not typing or listening); otherwise marks pending and redraws on the next return to greeting.
- Tests first: `tests/test_pwa_home.py` (resume and stream re-check, no redraw mid-answer), a backend test that the stream yields `waiting` after a board finishes.
- Live check: `tools/argyle_live.py` before and after.
